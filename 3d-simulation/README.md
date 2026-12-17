# Somewhere Beyond the Sun

[Download the three-minute film](Somewhere-Beyond-the-Sun.mp4) · [Read the storyboard](STORYBOARD.md)

![Six moments from the flight](stills.png)

A single camera flight through a low-poly world built from procedural geometry. Three lights carry the names Smita, Kush and Neil. The musical chapters pay tribute to Pink Floyd, Dire Straits and The Eagles through original arrangements and imagery. All sounds are synthesized from scratch.

## Render locally

Use Windows with Python 3.13, an OpenGL 3.3 GPU with 4× multisampling, Palatino Linotype and Georgia installed, and FFmpeg with libx264 on PATH. Run from this directory.

```powershell
python.exe -m pip install numpy pillow moderngl
python.exe score.py
python.exe film.py preview
python.exe film.py
```

The preview command produces a contact sheet. The full render replaces the MP4 with 4,320 frames at 1280 × 720, 24 fps, and stereo AAC audio. The intermediate WAV and preview are ignored by Git.
