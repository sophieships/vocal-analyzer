form Analyze clips
    sentence Folder
    natural Count 1
endform

for clip from 1 to count
    sound = Read from file: folder$ + "/" + string$ (clip) + ".wav"
    pitch = To Pitch (filtered autocorrelation): 0.01, 50, 800, 15, "no", 0.03, 0.09, 0.50, 0.055, 0.35, 0.14
    n = Get number of frames
    for i from 1 to n
        t = Get time from frame number: i
        f0 = Get value in frame: i, "Hertz"
        if f0 = undefined
            f0 = 0
        endif
        appendInfoLine: clip, tab$, t, tab$, f0
    endfor
    removeObject: pitch, sound
endfor
