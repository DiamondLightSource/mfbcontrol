#!/usr/bin/env python
import logging
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy import fft

from mfbcontrol.util import max_value

log = logging.getLogger(__name__)


@dataclass
class CorrectionResult:
    value: float
    target_freq_k: int
    bpm_fft_amp: ArrayLike
    mod_fft_amp: ArrayLike


def normalise_phase(phase: float) -> float:
    while phase > np.pi:
        phase -= 2 * np.pi

    while phase < -np.pi:
        phase += 2 * np.pi

    return phase


class MfbCalculator:
    control_period = None
    max_integral: float

    integral = 0
    bpm_fft: NDArray[np.complexfloating]
    mod_fft: NDArray[np.complexfloating]
    bpm_fft_amp = []
    mod_fft_amp = []

    def __init__(
        self,
        control_period,
        max_integral,
    ):
        self.control_period = control_period
        self.max_integral = max_integral

    def reset_integral(self):
        self.integral = 0

    def process_inputs(self, bpm_data: NDArray, mod_data: NDArray):
        # scipy.fft is un-annotated, so coerce to an NDArray
        self.bpm_fft = np.asarray(fft.fft(bpm_data))
        self.mod_fft = np.asarray(fft.fft(mod_data))
        self.bpm_fft_amp = np.absolute(self.bpm_fft) * 2 / len(bpm_data)
        self.mod_fft_amp = np.absolute(self.mod_fft) * 2 / len(mod_data)

    def get_bpm_amp(self):
        return self.bpm_fft_amp

    def get_mod_amp(self):
        return self.mod_fft_amp

    def calculate_correction(self, gain_p: int, gain_i: int):
        # skip DC and beyond Nyquist
        k = np.argmax(self.mod_fft_amp[2 : len(self.mod_fft_amp) // 2]) + 2
        fb_k = np.argmax(self.bpm_fft_amp[2 : len(self.bpm_fft_amp) // 2]) + 2
        expected_fb_k = np.argmax(self.bpm_fft_amp[k - 1 : k + 2]) + k - 1
        bpm_amp = self.bpm_fft_amp[expected_fb_k]
        bpm_phase = np.angle(self.bpm_fft)[expected_fb_k]
        max_bpm_amp = self.bpm_fft_amp[fb_k]
        mod_amp = self.mod_fft_amp[k]
        mod_phase = np.angle(self.mod_fft)[k]
        phase_diff = normalise_phase(bpm_phase - mod_phase)
        error = np.sign(phase_diff) * bpm_amp
        unlimited_integral = self.integral + error * self.control_period
        self.integral = max_value(unlimited_integral, self.max_integral)

        correction = gain_p * error + gain_i * self.integral

        log.debug(
            "Calculation: value = %f, k = %d, fb_k = %d, expected_fb_k = %d "
            "bpm_phase = %f, mod_phase = %f, phase_diff = %f, "
            "gain_p = %f, gain_i = %f, bpm_amp = %f, max_bpm_amp = %f,"
            "mod_amp = %f, integral = %f, unlimited_integral=%f",
            correction,
            k,
            fb_k,
            expected_fb_k,
            bpm_phase,
            mod_phase,
            phase_diff,
            gain_p,
            gain_i,
            bpm_amp,
            max_bpm_amp,
            mod_amp,
            self.integral,
            unlimited_integral,
        )

        return CorrectionResult(correction, int(k), self.bpm_fft_amp, self.mod_fft_amp)


def create_modulation_signal(
    mod_freq: int, mod_amp: float, samp_freq: int, duration: float = 1
) -> NDArray[np.float64]:
    t = np.linspace(0, duration, samp_freq)
    return np.cos(mod_freq * 2 * np.pi * t) * mod_amp
