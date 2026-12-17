"""Somewhere Beyond the Sun | original instrumental score.
Render with python score.py (NumPy only). 80 bpm, ten bars per chapter.
Pitch numbers are MIDI notes. All timbres are synthesized here, without samples.
"""
from pathlib import Path
import wave
import numpy as np

SR = 32000
B = .75
TAU = 2 * np.pi
rng = np.random.default_rng(312)
mix = np.zeros((180 * SR, 2), dtype=np.float32)
room = np.zeros_like(mix)


def place(start, sound, volume, pan=0., send=.25):
    i = round(start * SR)
    n = min(len(sound), len(mix) - i)
    if n <= 0:
        return
    lr = volume * np.sqrt([.5 - .5 * pan, .5 + .5 * pan])
    for j in range(2):
        v = lr[j] * sound[:n]
        mix[i:i+n, j] += v
        room[i:i+n, j] += send * v


def clock(duration):
    return np.arange(int(duration * SR), dtype=np.float32) / SR


def tone(at, midi, length, voice, level, pan=0., slide=0):
    attack, tail, decay, send = {
        'felt': (.009, 1.5, .86, .52), 'air': (.78, 1.5, .08, .55),
        'bass': (.021, .18, .56, .05), 'glass': (.013, 2.1, 1.03, .68),
        'lead': (.034, .42, .36, .63), 'pick': (.004, .39, 1.88, .31),
        'choir': (.27, .75, .22, .51),
    }[voice]
    t = clock(length + tail)
    freq = 440 * 2 ** ((midi - 69) / 12)
    p = TAU * freq * t
    if voice == 'air':
        sound = sum(np.sin(p * detune + a + .31 * np.sin(t * rate + a))
                    for detune, a, rate in [(1, 0, 3.2), (.997, .9, 3.8), (1.004, 2, 4.6)]) / 2
        sound += .22 * np.sin(p*2.001) + .12 * np.sin(3*p)
    elif voice == 'felt':
        sound = np.sin(p + .27 * np.sin(p*2) * np.exp(-3*t)) + .48*np.sin(2.001*p)*np.exp(-t)
        sound += .11 * np.sin(4.015*p) * np.exp(-6*t)
    elif voice == 'bass':
        sound = np.sin(p) + .38*np.sin(2*p) + .19*np.sin(3*p)*np.exp(-3*t)
    elif voice == 'glass':
        sound = np.sin(p) + .22*np.sin(2.003*p) + .17*np.sin(3.97*p)*np.exp(-3*t)
    elif voice == 'choir':
        q = p + .09*np.sin(30*t + pan)
        sound = np.sin(q) + .33*np.sin(2*q) + .22*np.sin(3*q) + .14*np.sin(4*q)
    else:
        # Brief slide from the note below, then finger vibrato.
        p += TAU * freq * .046 * (1-2**(-slide/12)) * np.exp(-t/.046)
        p += (.28 if voice == 'lead' else .045) * np.sin(31*t) * np.minimum(1, t*2)
        bright = np.exp(-3.5*t)
        sound = np.sin(p) + (.36+.24*bright)*np.sin(p*2.0002)
        sound += (.16+.21*bright)*np.sin(3.0008*p) + .18*bright*np.sin(5.003*p)
        sound += .04 * rng.standard_normal(len(t), dtype=np.float32) * np.exp(-130*t)
        sound = np.tanh(sound * 1.15)
    env = (1-np.exp(-t/attack))*np.exp(-decay*t)
    env *= np.maximum(0, 1 - np.maximum(0,t-length)/tail)**2
    place(at, sound*env, level, pan, send)


def hiss(length, low, high):
    t = clock(length)
    f = np.fft.rfftfreq(len(t), 1/SR)
    spec = np.fft.rfft(rng.normal(size=len(t)))
    x = np.fft.irfft(spec*np.exp(-(f/high)**2)*(1-np.exp(-(f/low)**2)), n=len(t))
    return x / x.std()


t = clock(.65)
kick = np.sin(TAU*(54*t + 3.6*(1-np.exp(-34*t)))) * np.exp(-8*t) * (1-np.exp(-200*t))
brush = (.44*hiss(.65, 950, 7200)*np.exp(-13*t) + .59*np.sin(TAU*189*t)*np.exp(-24*t))*(1-np.exp(-600*t))
shaker = hiss(.65, 6200, 11200)*np.exp(-30*t)*(1-np.exp(-180*t))

# Bass roots and open chord voicings in D major.
chords = {
    'D': (38, [50,57,62,66,69,76]), 'G': (31, [50,55,59,62,69,74]),
    'A': (33, [52,57,61,64,69,71]), 'B': (35, [50,54,59,62,66,73]),
    'E': (40, [52,55,59,62,67,71]), 'F': (30, [49,54,57,61,64,69]),
    'S': (33, [52,57,62,64,69,74]), 'C': (37, [52,57,61,64,69,76]),
}
changes = ['DDGGDBEGSA', 'DGBADGEBSA', 'BGDFBGESAA', 'DCBGDFGEAS', 'GADBGBEGSA', 'DGDBGEGADD']
# Recurring three-note call (A, D, F sharp) and its answers.
phrases = [
    '69 74 78|0|76 74|71|69 74 78|81 78|76 71|74|0|76',
    '69 74 78|79 78|73 74|76|69 74 78|79 81|83 79|78 74|76 74|73',
    '78 81|79 74|76 78|73|74 78|83 81|79 76|74|73 76|81',
    '69 74 78|76 73 69|71 74 78|74 71|69 74 78|81 76|79 78 74|76 71|73 76 81|74',
    '71 74 79|81 76|78 76 74|73 74|71 74 79|78 81|83 79|81 79 74|76 74|73 69',
    '69 74 78|79 81|78 74|73 74|71 74 79|76 71|74 79|76 73|74|0',
]
for section, progression in enumerate(changes):
    print('Chapter', section + 1, flush=True)
    for bar, chord in enumerate(progression):
        start = section*30 + bar*3
        root, notes = chords[chord]
        last = section == 5 and bar >= 8
        if section == 5 and bar == 9:
            break
        for i, pitch in enumerate(notes[:5]):
            tone(start, pitch, 4.2 if last else 2.44, 'air',
                 [.095,.087,.135,.052,.104,.108][section], (-1)**i*.67)
            if section in (0,1,5) or bar % 2 == 0:
                tone(start + i*.024, pitch, 2, 'felt', .105 if i < 4 else .066, (i-2)*.22)
        tone(start, root, 3.7 if last else 1.86, 'bass', .22 if section else .115)
        if last:
            for j, note in enumerate([62,69,74,78,81,86]):
                tone(start+j*.24, note, 2.8, 'glass', .084, .22*(j-2.5))
        moving = section >= 3 or (section == 1 and bar >= 3)
        if moving and not last:
            tone(start+2.5*B, root + (7 if chord!='C' else 3), 1.25*B, 'bass', .16)
            for j,index in enumerate([0,2,3,1,4,3,2,3]):
                when = start + j*B/2 + rng.uniform(.001,.018)
                tone(when, notes[index], .68, 'pick', rng.uniform(.106,.158), -.49)
                if section in (3,4,5) and j in (0,3,6):
                    for k,v in enumerate(notes[1:5]):
                        tone(when+.013*k, v+.035, .54, 'pick', .06, .61)
        if not last and ((section in (3,4,5)) or (section==1 and bar>=6) or (section==2 and bar>=6)):
            vol = .62 if section <= 2 else 1
            for beat in (0, 2, 2.5):
                place(start+beat*B, kick, (.32 if beat!=2.5 else .17)*vol, 0, .06)
            for beat in (1,3):
                place(start+beat*B+.017, brush, .21*vol, .13, .44)
            for tick in range(8):
                place(start+tick*B/2+rng.uniform(0,.014), shaker, (.031 if tick%2 else .018)*vol, -.32)
        phrase = list(map(int, phrases[section].split('|')[bar].split()))
        if phrase == [0]:
            continue
        for j, pitch in enumerate(phrase):
            beat = {1:[.05],2:[.05,2.5],3:[.05,1.5,2.5]}[len(phrase)][j]
            length = (3.53 if len(phrase)==1 else (2.1 if len(phrase)==2 and not j else 1.1))*B
            voice = ['glass','felt','lead','lead','lead','lead'][section]
            tone(start+B*beat,pitch,length,voice,[.15,.19,.205,.24,.203,.19][section],.07, 2 if j==0 else 0)
            if (section==1 and bar>=3) or section in (4,5):
                tone(start+B*beat+.035, pitch-12, length,'choir',.119,-.35)
            if (section==1 and bar>=6) or section in (4,5):
                harmony = min(notes, key=lambda x:abs(x-(pitch-5)))
                tone(start+B*beat+.07, harmony, length,'choir',.102,.51)
    if section > 0:
        t = clock(4.)
        place(section*30-2, hiss(4.,1800,9200)*np.sin(t*np.pi/4)**4, .029, .35, .78)

# Crossed dotted-eighth tape repeats and diffuse stereo reflections.
for i, gain in enumerate([.36,.225,.135,.082,.049,.029],1):
    k = round(i*.75*B*SR)
    mix[k:] += gain*room[:-k,::(-1 if i%2 else 1)]
for i in range(24):
    k = int(SR*rng.uniform(.029,.52))
    mix[k:] += .087*np.exp(-k/(SR*.35))*room[:-k,::(-1 if i%2 else 1)]
mix[:SR*2] *= np.linspace(0,1,SR*2)[:,None]
mix[-SR*4:] *= np.linspace(1,0,SR*4)[:,None]**1.5
mix = np.tanh(mix * 1.32)
mix *= .91/np.max(np.abs(mix))
with wave.open(str(Path(__file__).with_suffix('.wav')), 'wb') as wav:
    wav.setparams((2,2,SR,0,'NONE','NONE'))
    wav.writeframes((mix*32767).astype('<i2').tobytes())
print('Chapter RMS dB', 10*np.log10(np.mean(mix.reshape(6,-1)**2,axis=1)))
