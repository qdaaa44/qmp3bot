"""Gemini listens to the beat and adjudicates only DSP-derived BPM hypotheses."""
from __future__ import annotations
import json, os


def ai_review_tempo(audio_path: str, analysis: dict) -> dict:
    """Return validated BPM choice. Falls back safely if Gemini is unavailable."""
    api_key=os.getenv("GEMINI_API_KEY")
    if not api_key: return {"bpm":analysis["bpm"],"source":"DSP","note":"Gemini не подключён; использован ансамбль DSP."}
    from google import genai
    from google.genai import types
    client=genai.Client(api_key=api_key)
    uploaded=None
    try:
        uploaded=client.files.upload(file=audio_path)
        hypotheses=analysis.get("tempo_hypotheses",[])[:3]
        allowed=[]
        for h in hypotheses:
            allowed.extend([round(float(h["bpm"]),1),round(float(h["bpm"])/2,1),round(float(h["bpm"])*2,1)])
        allowed=sorted(set(x for x in allowed if 45<=x<=240))
        prompt=(
          "Ты — эксперт по ритму и битмейкингу. Прослушай приложенный музыкальный аудиофайл. "
          "Твоя задача — определить ощущаемый основной метрический пульс (BPM), а не просто частоту хай-хетов. "
          "Учитывай кик, снейр/клэп, бас, акценты и грув. DSP-измерения ниже — независимые кандидаты, "
          "а не истина. Выбери только один BPM из разрешённого списка, ближайший по значению. "
          "Если ощущаются half-time/double-time, выбери тот пульс, который лучше соответствует музыкальному счёту. "
          "НЕ придумывай число вне списка. Если неоднозначно, выбери наиболее вероятный и укажи low confidence. "
          "Верни строго JSON без Markdown: {\"bpm\": число, \"confidence\": \"high|medium|low\", \"reason\": \"коротко по-русски\"}.\n\n"
          f"DSP hypotheses: {json.dumps(hypotheses,ensure_ascii=False)}\n"
          f"Allowed BPM values: {json.dumps(allowed)}\n"
          "Если ни один вариант не звучит убедительно, выбери наиболее близкий из списка и поставь low."
        )
        model=os.getenv("GEMINI_AUDIO_MODEL",os.getenv("GEMINI_MODEL","gemini-3.5-flash-lite"))
        response=client.models.generate_content(model=model,contents=[uploaded,prompt],config=types.GenerateContentConfig(temperature=0.1,max_output_tokens=180,response_mime_type="application/json"))
        raw=(response.text or "").strip()
        data=json.loads(raw)
        chosen=float(data.get("bpm"))
        if not allowed or min(abs(chosen-v) for v in allowed)>0.6:
            raise ValueError("Gemini вернул BPM вне списка измеренных гипотез")
        # Snap to nearest allowed candidate to prevent model numeric drift.
        chosen=min(allowed,key=lambda v:abs(v-chosen))
        confidence=str(data.get("confidence","low")).lower()
        if confidence not in {"high","medium","low"}: confidence="low"
        return {"bpm":chosen,"source":"Gemini + DSP","confidence":confidence,"note":str(data.get("reason","Проверено по аудио"))[:180]}
    except Exception as exc:
        # AI failure must never break ordinary analysis or MP3 delivery.
        return {"bpm":analysis["bpm"],"source":"DSP fallback","confidence":"—","note":f"ИИ-проверка недоступна; оставлен результат DSP ({type(exc).__name__})."}
    finally:
        if uploaded is not None:
            try: client.files.delete(name=uploaded.name)
            except Exception: pass
        try: client.close()
        except Exception: pass
