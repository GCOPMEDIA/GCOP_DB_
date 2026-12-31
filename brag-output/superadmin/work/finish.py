"""Joins the frames and music into brag.mp4, then checks the file."""
import glob, imageio_ffmpeg, json, os, re, shutil, subprocess, sys
W=os.path.dirname(os.path.abspath(__file__)); O=os.path.dirname(W); FF=imageio_ffmpeg.get_ffmpeg_exe(); LOW=subprocess.BELOW_NORMAL_PRIORITY_CLASS
used=[f for n in range(len(glob.glob(W+"/frames/map*.json"))) for f in json.load(open(f"{W}/frames/map{n}.json"))]; total=74.4; poster=3.0; assert len(used)==2232,len(used)
pf=f"{W}/frames/{used[int(poster*30)]:05}.jpg"
# concat list: each drawn frame once, with how long it stays; the poster replaces frame 0
runs=[["poster",1]]
for u in used[1:]:
    if runs[-1][0]==u: runs[-1][1]+=1
    else: runs.append([u,1])
with open(W+"/list.txt","w") as f:
    for u,n in runs: f.write(f"file '{(pf if u=='poster' else f'{W}/frames/{u:05}.jpg').replace(chr(92),'/')}'\nduration {n/30:.6f}\n")
    f.write(f"file '{W.replace(chr(92),'/')}/frames/{used[-1]:05}.jpg'\n")
vf=f"[0]fps=30,scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[v];[1]scale=out_color_matrix=bt709:out_range=tv,format=yuv420p[l];[v][l]overlay=x='-W+W*t/{total}':y=H-16,split[big][s];[s]scale=1920:1080:flags=lanczos[small];[2:a]volume=3.5dB,asplit[a1][a2]"
def out(v,a,crf,name): return ["-map",f"[{v}]","-map",f"[{a}]","-frames:v","2232","-c:v","libx264","-preset","medium","-crf",crf,"-pix_fmt","yuv420p","-colorspace","bt709","-color_primaries","bt709","-color_trc","bt709","-c:a","aac","-b:a","192k","-t",str(total),"-movflags","+faststart",O+name]
r=subprocess.run([FF,"-y","-loglevel","error","-f","concat","-safe","0","-i",W+"/list.txt","-f","lavfi","-i","color=0x663399:s=3840x16:r=30","-i",W+"/music.wav","-filter_complex",vf,*out("small","a1","15","/brag.mp4"),*out("big","a2","18","/brag-4k.mp4")],creationflags=LOW,capture_output=True,text=True)
print("encode",r.returncode,r.stderr[-600:]); assert r.returncode==0
subprocess.run([FF,"-y","-loglevel","error","-i",O+"/brag.mp4","-frames:v","1","-q:v","2",O+"/brag.jpg"])
c=subprocess.run([FF,"-i",O+"/brag.mp4","-map","0:v","-c","copy","-f","null","-"],capture_output=True,text=True).stderr
print(re.findall(r"Duration: [^,]+|Video: .*|Audio: .*",c)[:3]); print("frames",re.findall(r"frame=\s*(\d+)",c)[-1],"expected 2232, drawn",len(set(used)),"MB",round(os.path.getsize(O+"/brag.mp4")/1e6,1))
ts=[0,10,17.4,21.6,25.5,29.6,32,38.9,46,53.5,68,73]; a=[FF,"-y","-loglevel","error"]
for t in ts: a+=["-ss",str(t),"-i",O+"/brag.mp4"]
n=len(ts); subprocess.run(a+["-filter_complex","".join(f"[{i}:v]scale=640:360,trim=end_frame=1[s{i}];" for i in range(n))+"".join(f"[s{i}]" for i in range(n))+f"xstack=inputs={n}:layout="+"|".join(f"{(i%3)*640}_{(i//3)*360}" for i in range(n)),"-frames:v","1",W+"/final.jpg"])
v=subprocess.run([FF,"-i",O+"/brag.mp4","-map","0:a","-af","ebur128=peak=true","-f","null","-"],capture_output=True,text=True).stderr; print(re.findall(r"I:\s+\S+ LUFS|Peak:\s+\S+ dBFS",v)[-2:])
