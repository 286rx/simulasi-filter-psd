"""
Simulasi Pemrosesan Sinyal Digital (PSD)
Judul: Analisis dan Reduksi Noise pada Sinyal Audio Menggunakan Filter Digital FIR dan IIR
Deskripsi: Verifikasi Python untuk web simulasi (index.html). Parameter, desain filter, dan cara
           menghitung SNR dibuat SAMA dengan web, sehingga angka ΔSNR di sini bisa dicocokkan
           dengan kartu "Peningkatan Kualitas (ΔSNR)" di web pada pengaturan awal.

Cara pakai:
    python simulasi_audio_filter.py                    # skenario default (sama dengan web)
    python simulasi_audio_filter.py --noise white      # ganti jenis noise
    python simulasi_audio_filter.py --no-show          # hanya simpan PNG, tanpa membuka jendela
"""

import argparse
import os
import sys

import numpy as np
import matplotlib

# --- Parameter (sama dengan web) ---------------------------------------------
FS = 16000                 # laju sampling 16 kHz (HD Voice)
SECONDS = 3.0              # 3 detik = 48.000 sampel
F_LOW, F_HIGH = 150, 3500  # preset "Bersihkan Vokal (BPF)"
TAPS = 41                  # orde FIR (M)
NOISE_AMP = 0.5
SEED = 2026                # noise acak ber-seed: hasil selalu sama


def parse_args():
    p = argparse.ArgumentParser(description="Simulasi filter FIR vs IIR (verifikasi web PSD)")
    p.add_argument("--noise", choices=["highfreq", "white", "lowfreq", "both"], default="highfreq",
                   help="jenis noise: highfreq=sinus 4.500 Hz (default), white=AWGN, lowfreq=hum 120 Hz, both=120 Hz + 5.000 Hz")
    p.add_argument("--no-show", action="store_true", help="jangan buka jendela grafik")
    return p.parse_args()


ARGS = parse_args()
if ARGS.no_show:
    matplotlib.use("Agg")
else:
    try:
        matplotlib.use("TkAgg")   # ringan dan tidak hang di Python 3.13
    except Exception:
        pass
import matplotlib.pyplot as plt  # noqa: E402
from scipy import signal          # noqa: E402


# --- 1. Sinyal uji ---------------------------------------------------------------
def make_signals(noise_type):
    n = np.arange(int(FS * SECONDS))
    t = n / FS
    env = 0.8 + 0.2 * np.sin(2 * np.pi * 3 * t)
    clean = env * (0.65 * np.sin(2 * np.pi * 440 * t) + 0.35 * np.sin(2 * np.pi * 880 * t))

    rng = np.random.default_rng(SEED)
    if noise_type == "highfreq":
        noise = np.sin(2 * np.pi * 4500 * t)
    elif noise_type == "white":
        noise = 0.45 * rng.standard_normal(len(t))
    elif noise_type == "lowfreq":
        noise = np.sin(2 * np.pi * 120 * t)
    else:
        noise = 0.6 * np.sin(2 * np.pi * 120 * t) + 0.6 * np.sin(2 * np.pi * 5000 * t)
    return t, clean, clean + NOISE_AMP * noise


# --- 2. Desain filter --------------------------------------------------------------
def design_fir():
    """Windowed-sinc Hamming, dinormalisasi 0 dB di tengah geometris passband (sama dengan web)."""
    h = signal.firwin(TAPS, [F_LOW, F_HIGH], pass_zero=False, window="hamming", scale=False, fs=FS)
    f_ref = np.sqrt(F_LOW * F_HIGH)
    _, H = signal.freqz(h, worN=[f_ref], fs=FS)
    return h / np.abs(H[0])


def design_iir():
    """Butterworth orde 4 per tepi: HPF orde 4 di f_low + LPF orde 4 di f_high (4 biquad)."""
    hp = signal.butter(4, F_LOW, btype="highpass", fs=FS, output="sos")
    lp = signal.butter(4, F_HIGH, btype="lowpass", fs=FS, output="sos")
    return np.vstack([hp, lp])


# --- 3. SNR dengan kompensasi delay otomatis ----------------------------------------
def best_lag(clean, y, max_lag=150):
    s, e = 300, len(clean) - 300 - max_lag
    errs = np.array([np.sum((y[s + L:e + L:3] - clean[s:e:3]) ** 2) for L in range(max_lag + 1)])
    # Sinyal periodik punya beberapa lag yang hampir sama baiknya (selisih 1 periode).
    # Ambil lag TERKECIL yang error-nya masih dalam 5% dari yang terbaik = delay fisik filter.
    return int(np.argmax(errs <= errs.min() * 1.05 + 1e-12))


def snr_gain(clean, noisy, y, lag):
    s, e = 300, len(clean) - 450
    c = clean[s:e]
    p_sig = np.sum(c ** 2)
    snr_in = 10 * np.log10(p_sig / np.sum((noisy[s:e] - c) ** 2))
    snr_out = 10 * np.log10(p_sig / np.sum((y[s + lag:e + lag] - c) ** 2))
    return snr_in, snr_out


def avg_spectrum_db(x, nfft=1024, frames=12):
    win = np.hanning(nfft)
    start, span = 1000, len(x) - nfft - 2000
    acc = np.zeros(nfft // 2)
    for k in range(frames):
        off = start + int(k * span / (frames - 1))
        X = np.fft.rfft(x[off:off + nfft] * win)[: nfft // 2]
        acc += np.abs(X / (nfft / 4)) ** 2
    return np.fft.rfftfreq(nfft, 1 / FS)[: nfft // 2], 10 * np.log10(np.maximum(acc / frames, 1e-9))


def run_simulation():
    t, clean, noisy = make_signals(ARGS.noise)
    h_fir = design_fir()
    sos_iir = design_iir()
    y_fir = signal.lfilter(h_fir, [1.0], noisy)
    y_iir = signal.sosfilt(sos_iir, noisy)

    lag_fir, lag_iir = best_lag(clean, y_fir), best_lag(clean, y_iir)
    snr_in, snr_fir = snr_gain(clean, noisy, y_fir, lag_fir)
    _, snr_iir = snr_gain(clean, noisy, y_iir, lag_iir)

    print("=== HASIL EVALUASI SNR ===")
    print(f"Skenario : BPF {F_LOW}-{F_HIGH} Hz, Fs = {FS} Hz, noise = {ARGS.noise} (amp {NOISE_AMP})")
    print(f"SNR Sinyal Input (Noisy)          : {snr_in:6.2f} dB")
    print(f"SNR Filter FIR (Hamming, {TAPS} taps) : {snr_fir:6.2f} dB (Peningkatan: {snr_fir - snr_in:+.2f} dB, lag penyelarasan {lag_fir} sampel)")
    print(f"SNR Filter IIR (Butterworth)      : {snr_iir:6.2f} dB (Peningkatan: {snr_iir - snr_in:+.2f} dB, lag penyelarasan {lag_iir} sampel)")

    # --- 4. Grafik 2x2 -------------------------------------------------------------
    fig, ax = plt.subplots(2, 2, figsize=(14, 9))

    # a. Domain waktu (hasil filter digeser sebesar delay-nya)
    i0, n = 8000, 400
    tm = np.arange(n) / FS * 1000
    ax[0, 0].plot(tm, noisy[i0:i0 + n], "r", alpha=0.4, label="Sinyal bising (input)")
    ax[0, 0].plot(tm, clean[i0:i0 + n], "g", lw=1.6, label="Sinyal asli")
    ax[0, 0].plot(tm, y_fir[i0 + lag_fir:i0 + lag_fir + n], "b", lw=1.8, label=f"Hasil FIR (ΔSNR {snr_fir - snr_in:+.1f} dB)")
    ax[0, 0].set(title="Domain Waktu: Bentuk Gelombang (25 ms)", xlabel="Waktu (ms)", ylabel="Amplitudo")

    # b. Spektrum FFT rata-rata
    f, s_noisy = avg_spectrum_db(noisy)
    _, s_fir = avg_spectrum_db(y_fir)
    ax[0, 1].axvspan(F_LOW, F_HIGH, color="g", alpha=0.08, label="Passband")
    ax[0, 1].plot(f, s_noisy, "r", alpha=0.5, label="Spektrum input")
    ax[0, 1].plot(f, s_fir, "b", lw=1.6, label="Spektrum hasil FIR")
    ax[0, 1].set(title="Domain Frekuensi: Spektrum FFT (dB)", xlabel="Frekuensi (Hz)", ylabel="Magnitudo (dB)",
                 xlim=(0, FS / 2), ylim=(-70, 5))

    # c. Respon magnitudo FIR vs IIR
    fr = np.linspace(1, FS / 2 - 1, 2000)
    _, H_fir = signal.freqz(h_fir, worN=fr, fs=FS)
    _, H_iir = signal.sosfreqz(sos_iir, worN=fr, fs=FS)
    ax[1, 0].axvspan(F_LOW, F_HIGH, color="g", alpha=0.08)
    ax[1, 0].plot(fr, 20 * np.log10(np.abs(H_fir) + 1e-9), "b", lw=1.8, label=f"FIR {TAPS} taps")
    ax[1, 0].plot(fr, 20 * np.log10(np.abs(H_iir) + 1e-9), color="orange", lw=1.8, label="IIR Butterworth orde 4+4")
    ax[1, 0].set(title="Respon Magnitudo |H(ω)|", xlabel="Frekuensi (Hz)", ylabel="dB", xlim=(0, FS / 2), ylim=(-90, 5))

    # d. Group delay FIR vs IIR (hanya di daerah yang magnitudonya > -20 dB)
    _, gd_fir = signal.group_delay((h_fir, [1.0]), w=fr, fs=FS)
    gd_iir = sum(signal.group_delay((s[:3], s[3:]), w=fr, fs=FS)[1] for s in sos_iir)
    gd_fir = np.where(20 * np.log10(np.abs(H_fir) + 1e-9) > -20, gd_fir, np.nan)
    gd_iir = np.where(20 * np.log10(np.abs(H_iir) + 1e-9) > -20, gd_iir, np.nan)
    ax[1, 1].axvspan(F_LOW, F_HIGH, color="g", alpha=0.08)
    ax[1, 1].plot(fr, gd_fir, "b", lw=1.8, label=f"FIR: datar {(TAPS - 1) // 2} sampel")
    ax[1, 1].plot(fr, gd_iir, color="orange", lw=1.8, label="IIR: puncak di dekat cutoff")
    ax[1, 1].set(title="Group Delay (sampel)", xlabel="Frekuensi (Hz)", ylabel="Delay (sampel)", xlim=(0, FS / 2))

    for a in ax.flat:
        a.grid(True, linestyle="--", alpha=0.5)
        a.legend(loc="upper right", fontsize=9)
    fig.suptitle(f"Simulasi PSD: FIR vs IIR pada BPF {F_LOW}–{F_HIGH} Hz (Fs = {FS} Hz)", fontsize=14, fontweight="bold")
    fig.tight_layout()

    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hasil_simulasi_filter.png")
    fig.savefig(out, dpi=300)
    print(f"\n[INFO] Grafik tersimpan di: {out}")
    if not ARGS.no_show:
        print("[INFO] Membuka jendela grafik Matplotlib...")
        plt.show()


if __name__ == "__main__":
    sys.exit(run_simulation())
