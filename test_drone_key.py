"""Regression tests for the Drone v2 dispatch and fallback contract."""
import os
import unittest
from unittest.mock import patch
import numpy as np
import drone_key
import key_analyzer


class DroneDispatchTest(unittest.TestCase):
    def setUp(self):
        self.sr = 44100
        self.audio = np.zeros(self.sr * 9, dtype=np.float32)
        self.features = np.ones((24, 12))
        self.stats = dict(chroma_focus=.8, spectral_flatness=.1, audible_notes=5)

    def test_class_mapping(self):
        self.assertEqual(list(drone_key._ORDER), list(range(0, 24, 2)) + list(range(1, 24, 2)))

    def test_default_drone_key_and_relative(self):
        logits = np.zeros(24); logits[12 + 9] = 3; logits[0] = 2.8
        with patch.dict(os.environ, {'QMP3_KEY_ENGINE': 'drone-v2'}), \
             patch('key_analyzer.describe', return_value=(self.features, self.stats)), \
             patch('drone_key.predict_logits', return_value=(logits, 1)), \
             patch('key_analyzer._cnn_windows') as legacy:
            key, _, diagnostics, alternative = key_analyzer.analyze_key(self.audio, self.sr)
        self.assertEqual(key, 'A minor')
        self.assertEqual(alternative, 'C major')
        self.assertEqual(diagnostics[0]['model'], 'drone-v2')
        legacy.assert_not_called()

    def test_no_tonal_evidence_does_not_invoke_model(self):
        with patch('key_analyzer.describe', return_value=(None, None)), \
             patch('drone_key.predict_logits') as model:
            result = key_analyzer.analyze_key(self.audio, self.sr)
        self.assertEqual(result[0], 'не определена')
        model.assert_not_called()

    def test_model_failure_switches_to_previous_detector(self):
        logits = np.zeros(24); logits[0] = 4
        with patch.dict(os.environ, {'QMP3_KEY_ENGINE': 'drone-v2'}), \
             patch('key_analyzer.describe', return_value=(self.features, self.stats)), \
             patch('drone_key.predict_logits', side_effect=ValueError('bad model')), \
             patch('key_analyzer._cnn_windows', return_value=None) as legacy, \
             patch('key_analyzer.rank_keys', return_value=(logits, logits, None)):
            with self.assertLogs('key_analyzer', level='ERROR'):
                result = key_analyzer.analyze_key(self.audio, self.sr)
        self.assertEqual(result[0], 'C major')
        legacy.assert_called_once()


if __name__ == '__main__':
    unittest.main()
