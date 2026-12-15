# Kuda animation update

This update keeps the existing room backgrounds, character PNG artwork, layout, and care controls. It replaces the previous small set of idle/walk/sleep motions with a more complete front-end motion controller.

## Added animation behavior
- smoother distance-based walking and turning;
- breathing, walk bounce, jump, dance, singing, smoking/puff, stretch, sad, angry, surprised, laugh, and happy reactions;
- lightweight floating heart, music-note, sparkle, smoke, and sleep effects;
- meal sequence with six bites, burger disappearance, drink/sip, and completion;
- sleep sequence that walks to the existing left-side bed area, sleeps, wakes, stretches, and returns;
- reduced-motion accessibility support;
- chat action support for wake, laugh, and surprised in addition to the existing actions;
- safer recovery from an interrupted meal/sleep session.

## Files changed
- `miniapp/index.html` — animation engine, action state handling, and effects.
- `kuda_web.py` — recognizes the added wake/laugh/surprised chat actions.

No room or character image assets were replaced or edited.
