"""Pitch measurement for plucked guitar notes.

Two stages:

1. Coarse pitch  - normalised autocorrelation (the "McLeod" method). Finds which
   note is sounding and is hard to fool with octave errors.
2. Fine pitch    - heterodyne phase tracking. The signal is mixed down around
   one partial (the fundamental, or overtone 2..5), and the rate at which the
   phase advances gives that partial's exact frequency over time. This is what
   gets the reading to a few hundredths of a cent, and because it follows one
   partial at a time it is not pulled sharp by a stiff string's overtones.

Everything here is plain NumPy so it can be ported later (JUCE / C++).
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

EPS = 1e-12

# Fixed capture formula (seconds after the pluck). Not user adjustable on purpose.
ATTACK_WINDOW = (0.02, 0.12)   # where the "attack pitch" is read
SETTLE_WINDOW = (0.30, 1.30)   # where the intonation value is read
MIN_SETTLED_SECONDS = 0.35     # shortest usable stretch of settled note
PARTIALS = 5                   # fundamental + overtones 2..5

# What a reading must look like before it is trusted. Added after the first run on a
# real interface, where a live input that was not a single plucked note got "captured".
MIN_CLARITY = 0.80             # how periodic the sound is (clean plucked notes score 0.95+)
OFF_NOTE_CENTS = 80.0          # further than this from the expected note = a different note
MAX_SCATTER_CENTS = 8.0        # frame-to-frame jitter of the settled pitch around its own smooth trend
MAX_WANDER_CENTS = 2.5         # the same after averaging over 0.2 s. A fast, regular wobble (mains hum
                               # beating against a nearby note) averages away and is harmless to the reading;
                               # noise, chords and bends do not average away.
MAX_GLIDE_CENTS = 15.0         # how far the pitch may still be sliding across the settle window
MIN_DECAY_DB = 0.8             # a plucked string fades; hum and held tones do not. On a real guitar
                               # (75 notes, 30 Dec 2026) the slowest fade was 2.6 dB, an open D string.
EARLY_WINDOW = (0.05, 0.45)    # where overtones are looked for if they have died by the settle window
OVERTONE_RANGE = (-8.0, 45.0)  # where a real string's overtones sit against exact multiples (cents)
SUBHARMONIC_DB = -14.0         # a tone this strong at 1/2, 1/3 or 1/4 of the pitch = a lower note is sounding


def cents(f: float, ref: float) -> float:
    return 1200.0 * float(np.log2(f / ref))


def level_db(x: np.ndarray) -> float:
    if len(x) == 0:
        return -120.0
    return 20.0 * float(np.log10(np.sqrt(np.mean(np.square(x))) + 1e-9))


def to_analysis_rate(x: np.ndarray, fs: float) -> tuple[np.ndarray, float]:
    """Bring 88.2/96/176.4/192 kHz input down to 44.1/48 kHz. Exact integer ratio,
    so no frequency error is introduced."""
    x = np.asarray(x, dtype=np.float64)
    q = int(max(1, round(fs / 48000.0)))
    if q == 1:
        return x, float(fs)
    taps = 32 * q + 1
    n = np.arange(taps) - (taps - 1) / 2.0
    fc = 0.45 / q
    h = 2 * fc * np.sinc(2 * fc * n) * np.blackman(taps)
    h /= h.sum()
    return np.convolve(x, h, mode="same")[::q], fs / q


# ----------------------------------------------------------------- coarse pitch
def nsdf(x: np.ndarray) -> np.ndarray:
    """Normalised square difference function (1 = perfect periodicity)."""
    x = x - x.mean()
    n = len(x)
    size = 1 << (2 * n - 1).bit_length()
    spec = np.fft.rfft(x, size)
    r = np.fft.irfft(spec * np.conj(spec))[:n]
    cs = np.concatenate(([0.0], np.cumsum(x * x)))
    tau = np.arange(n)
    m = cs[n - tau] + cs[n] - cs[tau]
    return np.where(m > EPS, 2.0 * r / np.maximum(m, EPS), 0.0)


def _parabola(seg: np.ndarray, i: int) -> tuple[float, float]:
    a, b, c = seg[i - 1], seg[i], seg[i + 1]
    d = a - 2 * b + c
    shift = 0.5 * (a - c) / d if abs(d) > EPS else 0.0
    return i + shift, float(b - 0.25 * (a - c) * shift)


def detect_pitch(x: np.ndarray, fs: float, fmin: float = 50.0, fmax: float = 1500.0,
                 k: float = 0.9) -> tuple[float, float] | None:
    """Free-running pitch detection. Returns (Hz, clarity 0..1) or None."""
    ns = nsdf(x)
    hi = min(len(ns) - 2, int(fs / fmin) + 1)
    lo = max(2, int(fs / fmax))
    seg = ns[: hi + 2]
    neg = np.where(seg < 0)[0]
    if len(neg) == 0:
        return None
    start = max(lo, int(neg[0]))
    s = seg[start: hi + 1]
    if len(s) < 3:
        return None
    idx = np.where((s[1:-1] > s[:-2]) & (s[1:-1] >= s[2:]) & (s[1:-1] > 0))[0] + 1 + start
    if len(idx) == 0:
        return None
    best = seg[idx].max()
    cand = int(idx[seg[idx] >= k * best][0])
    tau, clarity = _parabola(seg, cand)
    return fs / tau, clarity


def pitch_near(x: np.ndarray, fs: float, expected: float,
               window_cents: float = 250.0) -> tuple[float, float] | None:
    """Pitch detection restricted to +/- window_cents around an expected note."""
    ns = nsdf(x)
    span = 2.0 ** (window_cents / 1200.0)
    lo = max(2, int(np.floor(fs / (expected * span))))
    hi = min(len(ns) - 2, int(np.ceil(fs / (expected / span))))
    if hi <= lo:
        return None
    i = int(np.argmax(ns[lo: hi + 1])) + lo
    if i <= 1 or i >= len(ns) - 1:
        return None
    tau, clarity = _parabola(ns, i)
    return fs / tau, clarity


# ------------------------------------------------------------------- fine pitch
def heterodyne(x: np.ndarray, fs: float, fc: float, win: int, hop: int):
    """Mix x down by fc and low-pass with a sliding Hann window.
    Returns (frame centre times, complex amplitude per frame) or None."""
    n = len(x)
    if n < win + 2 * hop:
        return None
    y = x * np.exp(-2j * np.pi * fc / fs * np.arange(n))
    w = np.hanning(win)
    frames = np.lib.stride_tricks.sliding_window_view(y, win)[::hop]
    z = frames @ w
    t = (np.arange(len(z)) * hop + (win - 1) / 2.0) / fs
    return t, z * (2.0 / w.sum())


def inst_freq(t: np.ndarray, z: np.ndarray, fs: float, fc: float, hop: int):
    """Instantaneous frequency between successive frames."""
    dphi = np.angle(z[1:] * np.conj(z[:-1]))
    f = fc + dphi * fs / (2 * np.pi * hop)
    amp = np.sqrt(np.abs(z[1:]) * np.abs(z[:-1]))
    tm = 0.5 * (t[1:] + t[:-1])
    return tm, f, amp


def robust_freq(f: np.ndarray, amp: np.ndarray) -> tuple[float, float]:
    """Mean frequency after rejecting outliers.
    Returns (Hz, spread in cents)."""
    f = np.where(np.isfinite(f) & (f > 0), f, np.nan)
    if np.isnan(f).all():
        return float("nan"), float("inf")
    med = float(np.nanmedian(f))
    ok = ~np.isnan(f)
    f, amp = f[ok], amp[ok]
    c = 1200.0 * np.log2(f / med)
    c0 = np.median(c)
    mad = float(np.median(np.abs(c - c0)))
    keep = np.abs(c - c0) <= max(3 * 1.4826 * mad, 0.5)
    if not keep.any():
        return med, 1.4826 * mad
    # Plain average, on purpose. Weighting by loudness looks sensible but pulls the answer
    # toward any steady tone sharing the filter with the note (mains-hum harmonics do, on
    # single coils): loudness and pitch wobble together as the two beat, and a weighted
    # mean lands on their power centroid. An unweighted mean of the wobble is zero.
    return float(np.mean(f[keep])), 1.4826 * mad


def _window_for(f: float, fs: float, n_available: int) -> tuple[int, int]:
    """Analysis window of about 8 periods: long enough to isolate one partial
    from its neighbours, short enough to follow the pitch as it settles."""
    win = int(np.clip(round(8 * fs / f), 256, 8192))
    win = min(win, max(64, n_available // 3))
    return win, max(1, win // 8)


# ------------------------------------------------------------------ live reading
def live_pitch(x: np.ndarray, fs: float, expected: float | None = None):
    """Quick reading for the on-screen needle. x = the last ~0.25 s of audio.
    Returns (Hz, clarity) or None."""
    x, fs = to_analysis_rate(x, fs)
    x = x - x.mean()
    got = None
    if expected:
        got = pitch_near(x, fs, expected, 320.0)
        if got and got[1] < 0.55:
            got = None
    if got is None:
        got = detect_pitch(x, fs)
    if got is None:
        return None
    f0, clarity = got
    win, hop = _window_for(f0, fs, len(x))
    h = heterodyne(x, fs, f0, win, hop)
    if h is None:
        return f0, clarity
    tm, f, amp = inst_freq(*h, fs, f0, hop)
    if len(f) < 2:
        return f0, clarity
    fine, _ = robust_freq(f, amp)
    if abs(cents(fine, f0)) > 60:      # tracker fell off the note; trust the coarse value
        fine = f0
    return fine, clarity


# -------------------------------------------------------------- full-note result
@dataclass
class NoteResult:
    ok: bool
    reason: str = ""
    kind: str = ""                # why it failed: quiet short unclear off_note unsteady no_decay no_overtones
    heard: float = 0.0            # for off_note: the pitch that was actually there, Hz
    diag: dict = field(default_factory=dict)   # the numbers each check looked at (for the capture log)
    freq: float = 0.0             # settled fundamental, Hz
    freq_blend: float = 0.0       # loudness-weighted blend of partials 1..5 (as a fundamental), Hz
    spread_cents: float = 0.0     # how steady the settled reading was
    attack_cents: float = 0.0     # attack pitch minus settled pitch
    settled_seconds: float = 0.0
    peak_db: float = -120.0
    partial_cents: list = field(default_factory=list)   # overtone k vs exactly k x fundamental
    partial_db: list = field(default_factory=list)      # level of each partial vs the loudest
    inharmonicity: float | None = None                  # stiffness coefficient B
    contour_t: list = field(default_factory=list)       # seconds after the pluck
    contour_cents: list = field(default_factory=list)   # pitch vs settled pitch


def analyze_note(x: np.ndarray, fs: float, expected: float,
                 search_cents: float = 250.0) -> NoteResult:
    """Analyse one recorded pluck (a little silence, the attack, the sustain)."""
    x, fs = to_analysis_rate(x, fs)
    x = x - x.mean()
    d: dict = {}                              # filled in as the checks run; returned with every result

    # Envelope in 5 ms steps, to find the pluck and how long the note lasted.
    hop_e = max(1, int(fs * 0.005))
    ne = len(x) // hop_e
    if ne < 40:
        return NoteResult(False, "Note too short. Let it ring for about a second.", "short", diag=d)
    env = np.sqrt(np.mean(x[: ne * hop_e].reshape(ne, hop_e) ** 2, axis=1) + 1e-20)
    i_peak = int(np.argmax(env))
    peak = float(env[i_peak])
    peak_db = 20 * np.log10(peak + 1e-9)
    if peak_db < -66:
        return NoteResult(False, "Signal too quiet. Turn up the interface gain.", "quiet", peak_db=peak_db, diag=d)
    d["peak_db"] = round(float(peak_db), 1)
    rising = np.where(env[: i_peak + 1] >= 0.25 * peak)[0]
    onset = float(rising[0] * hop_e / fs) if len(rising) else 0.0

    # Coarse pitch from a block just after the attack.
    period = fs / expected
    i0 = int((onset + 0.10) * fs)
    block = x[i0: i0 + int(max(4096, 8 * period))]
    if len(block) < 4 * period:
        return NoteResult(False, "Note too short. Let it ring for about a second.", "short", peak_db=peak_db, diag=d)
    got = pitch_near(block, fs, expected, search_cents)
    if got is not None:
        d["clarity"], d["coarse_hz"] = round(float(got[1]), 3), round(float(got[0]), 3)
    if got is None or got[1] < MIN_CLARITY:
        return NoteResult(False, "That wasn't one clear note. Pluck a single string and keep the others muted.",
                          "unclear", peak_db=peak_db, diag=d)
    fc = got[0]

    win, hop = _window_for(fc, fs, len(x))
    sel = None
    for _ in range(2):                       # second pass re-centred on the first answer
        h = heterodyne(x, fs, fc, win, hop)
        if h is None:
            return NoteResult(False, "Note too short. Let it ring for about a second.", "short", peak_db=peak_db, diag=d)
        tm, f, amp = inst_freq(*h, fs, fc, hop)
        tm = tm - onset
        loud = amp >= amp.max() * 10 ** (-34 / 20)
        sel = (tm >= SETTLE_WINDOW[0]) & (tm <= SETTLE_WINDOW[1]) & loud
        if sel.sum() < 4:
            return NoteResult(False, "Note died too fast. Pluck a little firmer and let it ring.",
                              "short", peak_db=peak_db, diag=d)
        settled = float(tm[sel].max() - tm[sel].min())
        if settled < MIN_SETTLED_SECONDS:
            return NoteResult(False, "Note died too fast. Pluck a little firmer and let it ring.",
                              "short", peak_db=peak_db, diag=d)
        fc, spread = robust_freq(f[sel], amp[sel])
    f1 = fc
    d["hz"], d["spread"], d["settled_s"] = round(float(f1), 4), round(float(spread), 2), round(settled, 2)

    # ---- is this really the outlined note, held steady, from a plucked string?
    # Every test is written so that a NaN fails it.
    if not (np.isfinite(f1) and f1 > 0 and np.isfinite(spread)):
        return NoteResult(False, "That wasn't one clear note. Pluck a single string and keep the others muted.",
                          "unclear", peak_db=peak_db, diag=d)
    if not abs(cents(f1, expected)) <= OFF_NOTE_CENTS:
        return NoteResult(False, "That was a different note.", "off_note", heard=f1, peak_db=peak_db, diag=d)
    usable = sel & np.isfinite(f) & (f > 0)
    if usable.sum() < 4:
        return NoteResult(False, "That wasn't one clear note. Pluck a single string and keep the others muted.",
                          "unclear", peak_db=peak_db, diag=d)
    c_sel = 1200.0 * np.log2(f[usable] / f1)
    t_sel = tm[usable]
    slope, offset = np.polyfit(t_sel, c_sel, 1)                 # a settling pitch slides smoothly...
    resid = c_sel - (slope * t_sel + offset)
    scatter = 1.4826 * float(np.median(np.abs(resid - np.median(resid))))   # ...noise and chords jump about
    k = max(1, int(round(0.2 * fs / hop)))
    wander = scatter
    if len(resid) >= 3 * k and k > 1:
        smooth = np.convolve(resid, np.ones(k) / k, mode="valid")
        wander = 1.4826 * float(np.median(np.abs(smooth - np.median(smooth))))
    d["scatter"], d["wander"], d["glide"] = round(scatter, 2), round(wander, 2), round(float(slope) * settled, 2)
    if not (scatter <= MAX_SCATTER_CENTS and wander <= MAX_WANDER_CENTS):
        return NoteResult(False, "The pitch wasn't steady. Let one note ring on its own, with the other "
                                 "strings muted.", "unsteady", peak_db=peak_db, diag=d)
    if not abs(slope) * settled <= MAX_GLIDE_CENTS:
        return NoteResult(False, "The pitch was still sliding. Pluck more lightly, and don't bend or retune "
                                 "while it rings.", "unsteady", peak_db=peak_db, diag=d)
    head = (tm >= 0.05) & (tm <= 0.25)
    tail = sel & (tm >= tm[sel].max() - 0.25)
    if head.sum() >= 2 and tail.sum() >= 2:
        drop_db = 20.0 * float(np.log10((np.sqrt(np.mean(amp[head] ** 2)) + EPS) / (np.sqrt(np.mean(amp[tail] ** 2)) + EPS)))
        env_tail = env[min(ne - 1, int((onset + tm[sel].max() - 0.25) * fs / hop_e)): min(ne, int((onset + tm[sel].max()) * fs / hop_e) + 1)]
        env_head = env[int((onset + 0.05) * fs / hop_e): int((onset + 0.25) * fs / hop_e) + 1]
        if len(env_tail) and len(env_head):
            drop_db = max(drop_db, 20.0 * float(np.log10((np.sqrt(np.mean(env_head ** 2)) + EPS) / (np.sqrt(np.mean(env_tail ** 2)) + EPS))))
        d["decay_db"] = round(drop_db, 1)
        if not drop_db >= MIN_DECAY_DB:
            return NoteResult(False, "That sounded like hum or a held tone, not a plucked note. Check the input "
                                     "channel, then pluck the string once.", "no_decay", peak_db=peak_db, diag=d)

    # A lower note whose 2nd, 3rd or 4th overtone lands on the expected pitch (the open string
    # played instead of its 12th fret, or the wrong string) would otherwise pass for it.
    a_fund = float(np.sqrt(np.mean(amp[sel] ** 2)))
    for m in (2, 3, 4):
        f_sub = f1 / m
        if f_sub < 35.0:
            break
        w_sub, h_sub = _window_for(f_sub, fs, len(x))
        hs = heterodyne(x, fs, f_sub, w_sub, h_sub)
        if hs is None:
            continue
        ts, fsub, asub = inst_freq(*hs, fs, f_sub, h_sub)
        ts = ts - onset
        ss = (ts >= SETTLE_WINDOW[0]) & (ts <= SETTLE_WINDOW[1])
        if ss.sum() < 2:
            continue
        a_sub = float(np.sqrt(np.mean(asub[ss] ** 2)))
        steady = float(np.median(np.abs(1200.0 * np.log2(np.maximum(fsub[ss], EPS) / f_sub))))
        d[f"sub{m}_db"] = round(20.0 * float(np.log10(a_sub / (a_fund + EPS) + EPS)), 1)
        if a_sub >= a_fund * 10 ** (SUBHARMONIC_DB / 20) and steady < 30.0:
            return NoteResult(False, "That was a lower note.", "off_note", heard=f_sub, peak_db=peak_db, diag=d)

    att = (tm >= ATTACK_WINDOW[0]) & (tm <= ATTACK_WINDOW[1])
    attack_c = cents(float(np.median(f[att])), f1) if att.sum() >= 2 else 0.0

    # Pitch contour for the "life of the note" plot.
    show = (tm >= -0.02) & (tm <= 1.6) & (amp >= amp.max() * 10 ** (-40 / 20))
    ct, cc = tm[show], 1200.0 * np.log2(np.maximum(f[show], EPS) / f1)
    if len(ct) > 90:
        pick = np.linspace(0, len(ct) - 1, 90).astype(int)
        ct, cc = ct[pick], cc[pick]
    cc = np.clip(cc, -60, 60)

    # Overtones 2..5: each measured the same way, then compared with exact multiples.
    p_cents, p_amp = [0.0], [float(np.sqrt(np.mean(amp[sel] ** 2)))]
    early_cents: list[float] = []
    for k in range(2, PARTIALS + 1):
        if k * f1 > 0.45 * fs:
            break
        hk = heterodyne(x, fs, k * f1, win, hop)
        if hk is None:
            break
        tk, fk, ak = inst_freq(*hk, fs, k * f1, hop)
        tk = tk - onset
        sk = (tk >= SETTLE_WINDOW[0]) & (tk <= SETTLE_WINDOW[1])
        if sk.sum() < 4:
            break
        fk_bar, sp = robust_freq(fk[sk], ak[sk])
        a_k = float(np.sqrt(np.mean(ak[sk] ** 2)))
        # High notes can lose their overtones before the settle window opens (seen on the real
        # guitar: fret 12 and 17 on the top strings). They were there just after the pluck, and
        # that is enough to show this is a string. Checked against the fundamental at the same time.
        ek = (tk >= EARLY_WINDOW[0]) & (tk <= EARLY_WINDOW[1])
        if ek.any():
            ek &= ak >= ak[ek].max() * 10 ** (-20 / 20)      # only while the overtone is still ringing
        if ek.sum() >= 8:
            t_end = float(tk[ek].max())
            e1 = (tm >= EARLY_WINDOW[0]) & (tm <= t_end)     # the fundamental over the same stretch
            if e1.sum() >= 4:
                f1_early, _ = robust_freq(f[e1], amp[e1])
                fk_early, sp_early = robust_freq(fk[ek], ak[ek])
                loud = float(ak[ek].max()) >= float(amp[e1].max()) * 10 ** (-40 / 20)
                if loud and np.isfinite(fk_early) and np.isfinite(f1_early) and fk_early > 0 and f1_early > 0 \
                        and sp_early <= 6.0:
                    early_cents.append(cents(fk_early, k * f1_early))
        # ignore overtones that are buried or that the tracker could not hold steady
        if a_k < p_amp[0] * 10 ** (-46 / 20) or sp > 6.0:
            p_cents.append(float("nan"))
            p_amp.append(a_k)
            continue
        p_cents.append(cents(fk_bar, k * f1))
        p_amp.append(a_k)

    pc = np.array(p_cents)
    pa = np.array(p_amp)
    good = ~np.isnan(pc)
    # A plucked string always carries overtones, a little sharp of exact multiples.
    # Hum pickup, test tones and broadband noise do not pass this.
    d["overtones"] = " ".join("-" if np.isnan(v) else f"{v:+.1f}" for v in pc[1:])
    real = good[1:] & (pc[1:] >= OVERTONE_RANGE[0]) & (pc[1:] <= OVERTONE_RANGE[1]) if len(pc) > 1 else np.array([])
    early_real = any(OVERTONE_RANGE[0] <= v <= OVERTONE_RANGE[1] for v in early_cents)
    d["early_overtones"] = " ".join(f"{v:+.1f}" for v in early_cents)
    if len(pc) > 1 and not (real.any() or early_real):
        return NoteResult(False, "That didn't look like a plucked string: no clean overtones. Check the input "
                                 "channel and mute the other strings.", "no_overtones", peak_db=peak_db, diag=d)
    blend_c = float(np.sum(pc[good] * pa[good]) / np.sum(pa[good])) if good.any() else 0.0
    ks = np.arange(1, len(pc) + 1)
    b_coeff = None
    gk = good & (ks >= 2)
    if gk.sum() >= 2:
        y = (2.0 ** (pc[gk] / 1200.0)) ** 2 - 1.0          # (f_k / (k f_1))^2 - 1 = B (k^2 - 1)
        xk = ks[gk] ** 2 - 1.0
        wk = pa[gk]
        b_coeff = float(np.sum(wk * y * xk) / np.sum(wk * xk * xk))
    ref = pa.max() if pa.max() > 0 else 1.0

    return NoteResult(
        ok=True, freq=f1, freq_blend=f1 * 2.0 ** (blend_c / 1200.0),
        spread_cents=float(spread), attack_cents=float(attack_c), settled_seconds=settled,
        peak_db=float(peak_db),
        partial_cents=[None if np.isnan(v) else round(float(v), 3) for v in pc],
        partial_db=[round(20 * float(np.log10(a / ref + 1e-9)), 1) for a in pa],
        inharmonicity=b_coeff, diag=d,
        contour_t=[round(float(v), 4) for v in ct],
        contour_cents=[round(float(v), 3) for v in cc],
    )
