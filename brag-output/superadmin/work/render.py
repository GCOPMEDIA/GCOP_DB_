"""stills: python render.py stills 1 5.2 ...   video: python render.py video"""
import base64, json, os, traceback, subprocess, sys, threading, time, urllib.request, tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import imageio_ffmpeg, websocket
W=os.path.dirname(os.path.abspath(__file__)); ROOT=os.path.abspath(os.path.join(W,"..","..","..")); FPS=30; PORT=8797
SCALE=int(os.environ.get('SCALE','2')); PART,PARTS=map(int,os.environ.get('PART_OF','0/1').split('/'))  # 2 = draw at 4K; PART_OF=0/6 draws the first sixth
class H(SimpleHTTPRequestHandler):
    def translate_path(self,path):
        path=path.split("?")[0]; base=ROOT if path.startswith("/staticfiles/") else W
        return os.path.join(base,*[x for x in path.split("/") if x and x!=".."])
    def log_message(self,*a): pass
srv=ThreadingHTTPServer(("127.0.0.1",PORT),H); threading.Thread(target=srv.serve_forever,daemon=True).start()
failed=False
LOW=subprocess.BELOW_NORMAL_PRIORITY_CLASS
prof=os.path.join(tempfile.gettempdir(),"gcop-video-edge")
edge=subprocess.Popen([r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe","--headless=new",*os.environ.get("EDGE_FLAGS","--disable-gpu").split(),"--remote-debugging-port=9337","--remote-allow-origins=*","--no-first-run","--hide-scrollbars","--force-color-profile=srgb","--user-data-dir="+prof,"about:blank"],creationflags=LOW,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
try:
    for _ in range(80):
        try: tabs=json.load(urllib.request.urlopen("http://127.0.0.1:9337/json")); break
        except OSError: time.sleep(.25)
    ws=websocket.create_connection(next(t for t in tabs if t["type"]=="page")["webSocketDebuggerUrl"],timeout=25)
    n=0
    def call(m,**p):
        global n; n+=1; ws.send(json.dumps({"id":n,"method":m,"params":p}))
        while True:
            r=json.loads(ws.recv())
            if r.get("id")==n:
                if "error" in r: raise RuntimeError(r["error"])
                return r["result"]
    def js(e):
        r=call("Runtime.evaluate",expression=e,awaitPromise=True,returnByValue=True)
        if "exceptionDetails" in r: raise RuntimeError(r["exceptionDetails"]["exception"].get("description"))
        return r["result"].get("value")
    call("Emulation.setDeviceMetricsOverride",width=1920,height=1080,deviceScaleFactor=SCALE,mobile=False)
    call("Emulation.setEmulatedMedia",features=[{"name":"prefers-color-scheme","value":"light"}])
    call("Page.enable"); call("Page.navigate",url=f"http://127.0.0.1:{PORT}/index.html")
    for _ in range(80):
        if js("typeof window.ready"  )=="object": break
        time.sleep(.25)
    print("page",js("document.readyState+[...document.querySelectorAll(\"iframe\")].map(f=>\" \"+f.src.split(\"/\").pop()+\":\"+f.contentDocument.readyState)"),flush=True); js("window.ready"); print("ready",flush=True); total=js("TOTAL")
    last=image=None; drawn=0
    def shot(t,fmt="jpeg"):
        global last, image, drawn
        sig=js(f"seek({t})")
        if sig!=last: image=base64.b64decode(call("Page.captureScreenshot",format="jpeg",quality=98)["data"]); last=sig; drawn+=1
        return image
    if sys.argv[1]=="time":
        for label,s in (("form typing",13.2),("scrolling",16.0),("big text",.2),("list rows",49.0)):
            a=time.time(); [js(f"seek({s+k/30})") for k in range(4)]; b=time.time(); [shot(s+k/30) for k in range(4)]; c=time.time()
            print(label,"seek",round((b-a)/4,3),"seek+shot",round((c-b)/4,3),flush=True)
    elif sys.argv[1]=="stills":
        os.makedirs(W+"/stills",exist_ok=True)
        for t in map(float,sys.argv[2:]): open(f"{W}/stills/{t:05.2f}.jpg","wb").write(shot(t))
        a=time.time(); [shot(16.5+k/30) for k in range(10)]; print("total",total,"sec/frame",round((time.time()-a)/10,3))
    else:  # draw: saves changed frames to frames/, and continues where it stopped
        os.makedirs(W+"/frames",exist_ok=True); frames=round(total*FPS); a=time.time(); lo,hi=frames*PART//PARTS,frames*(PART+1)//PARTS; mapf=f"{W}/frames/map{PART}.json"
        used=json.load(open(mapf)) if os.path.exists(mapf) else []
        for f in range(lo+len(used),hi):
            before=drawn; img=shot(f/FPS)
            if drawn>before: open(f"{W}/frames/{f:05}.jpg","wb").write(img); used.append(f)
            else: used.append(used[-1])
            if f%60==0 or f==hi-1: json.dump(used,open(mapf,"w")); print(f,hi,"drawn",drawn,round(time.time()-a),"s",flush=True)
        print("ALL DRAWN",len(used),flush=True)
except BaseException:
    traceback.print_exc(); sys.stderr.flush(); failed=True
finally:
    try: ws.send(json.dumps({"id":0,"method":"Browser.close"})); edge.wait(8)
    except Exception: edge.kill()
    sys.stdout.flush(); os._exit(1 if failed else 0)
