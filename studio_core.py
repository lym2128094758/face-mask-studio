import json
import math
import os
import struct
import sys
import threading
import time
from collections import deque
from pathlib import Path
from uuid import uuid4

import cv2
import mediapipe as mp
import numpy as np
from PIL import Image

from gesture import Gesture
from render3d import FaceMotion, MaskRenderer

ROOT = Path(getattr(sys,"_MEIPASS",Path(__file__).resolve().parent))
ASSETS = ROOT/"assets"
DATA = Path(os.environ.get("LOCALAPPDATA",Path.home()))/"FaceMaskStudio"
cv2.setNumThreads(2)


class Library:
    def __init__(self, data=DATA):
        self.data=Path(data)
        self.data.mkdir(parents=True,exist_ok=True)
        self.file=self.data/"library.json"
        self.assets=[]
        for i,item in enumerate(json.loads((ASSETS/"anchors.json").read_text(encoding="utf-8"))["assets"]):
            asset=dict(item, kind="glb", builtin=i, path=ASSETS/item["model"], thumb=ASSETS/"thumbs"/f"{item['id']}.png")
            self.assets.append(asset)
        if self.file.exists():
            try:
                saved=json.loads(self.file.read_text(encoding="utf-8"))
                for item in saved:
                    path=self.data/Path(item["file"]).name
                    if path.is_file():
                        self.assets.append(dict(item,path=path,thumb=path if item["kind"]=="png" else None))
            except (KeyError,ValueError,TypeError,OSError):
                pass

    def save(self):
        saved=[{key:a[key] for key in ("id","name","kind","file")} for a in self.assets if "file" in a]
        temp=self.file.with_suffix(".tmp")
        temp.write_text(json.dumps(saved,ensure_ascii=False,indent=2),encoding="utf-8")
        temp.replace(self.file)

    def add(self,source):
        kind=source.suffix.lower().lstrip(".")
        if kind not in {"png","glb"} or source.stat().st_size>25*1024*1024:
            raise ValueError("请选择 25 MB 以内的透明 PNG 或 GLB。")
        if kind=="png":
            with Image.open(source) as im:
                if im.format!="PNG" or not (64<=im.width<=2048 and 64<=im.height<=2048):
                    raise ValueError("PNG 的宽高须在 64 到 2048 像素之间。")
                sample=im.convert("RGBA").getchannel("A").getextrema()
                if sample[0]==255 or sample[1]==0:
                    raise ValueError("PNG 须包含可见内容和透明背景。")
        else:
            validate_glb(source)
        uid=uuid4().hex
        dest=self.data/f"{uid}.{kind}"
        dest.write_bytes(source.read_bytes())
        item={"id":uid,"name":source.stem[:40],"kind":kind,"file":dest.name,
              "path":dest,"thumb":dest if kind=="png" else None}
        self.assets.append(item)
        self.save()
        return item

    def remove(self,asset):
        if "file" in asset:
            self.assets.remove(asset)
            self.save()


def validate_glb(path):
    msg="请导入 GLB 2.0 静态三角网格，应用物体变换并导出顶点法线。正面朝 +Z，Y 轴向上。"
    try:
        b=path.read_bytes()
        magic,version,total,head,typ=struct.unpack_from("<4sIIII",b)
        if magic!=b"glTF" or version!=2 or total!=len(b) or typ!=0x4E4F534A:
            raise ValueError(msg)
        d=json.loads(b[20:20+head])
        size,bin_type=struct.unpack_from("<II",b,20+head)
        if bin_type!=0x004E4942 or size>len(b)-28-head or len(d["buffers"])!=1 or "uri" in d["buffers"][0]:
            raise ValueError(msg)
        if d.get("skins") or d.get("animations"):
            raise ValueError(msg)
        for node in d.get("nodes",[]):
            if any(k in node for k in ("matrix","translation","rotation","scale")):
                raise ValueError(msg)
        pieces=[p for mesh in d["meshes"] for p in mesh["primitives"]]
        if not 1<=len(pieces)<=150:
            raise ValueError(msg)
        count=0
        for p in pieces:
            if p.get("mode",4)!=4:
                raise ValueError(msg)
            fields=[(p["attributes"]["POSITION"],"VEC3",{5126},12),(p["attributes"]["NORMAL"],"VEC3",{5126},12),
                    (p["indices"],"SCALAR",{5123,5125},0)]
            sizes=[]
            for i,tag,kinds,stride in fields:
                a=d["accessors"][i]
                v=d["bufferViews"][a["bufferView"]]
                width=stride or (2 if a["componentType"]==5123 else 4)
                step=v.get("byteStride",width)
                start=v.get("byteOffset",0)+a.get("byteOffset",0)
                if a["type"]!=tag or a["componentType"] not in kinds or a.get("sparse") or not 0<a["count"]<=750000 or not width<=step<=252 or not 0<=start<=size-width-(a["count"]-1)*step:
                    raise ValueError(msg)
                sizes.append(a["count"])
            if sizes[0]!=sizes[1] or sizes[2]%3:
                raise ValueError(msg)
            count+=sizes[0]
        if count>350000:
            raise ValueError("模型的顶点过多，请简化至 35 万顶点以内。")
    except (KeyError,IndexError,TypeError,struct.error,UnicodeError) as exc:
        raise ValueError(msg) from exc


def overlay_png(frame,mask,points):
    h,w=frame.shape[:2]
    mh,mw=mask.shape[:2]
    src=np.array([[mw*.36,mh*.43],[mw*.64,mh*.43],[mw*.50,mh*.69]],np.float32)
    target=points.astype(np.float32)
    trans=cv2.getAffineTransform(src,target)
    edges=np.array([[[0,0],[mw,0],[mw,mh],[0,mh]]],np.float32)
    corners=cv2.transform(edges,trans)[0]
    x0,y0=np.maximum([0,0],np.floor(corners.min(axis=0))).astype(int)
    x1,y1=np.minimum([w,h],np.ceil(corners.max(axis=0))).astype(int)
    if x1<=x0 or y1<=y0:
        return frame
    trans[:,2]-=[x0,y0]
    patch=cv2.warpAffine(mask,trans,(x1-x0,y1-y0))
    out=frame.copy()
    roi=out[y0:y1,x0:x1]
    roi[:]=np.clip(patch[:,:,:3]+roi*(1-patch[:,:,3:4]/255),0,255).astype(np.uint8)
    return out


class CameraSession:
    def __init__(self, library, settings, camera=0):
        self.library=tuple(library)
        self.settings=settings
        self.camera=camera
        self.frames=deque(maxlen=1)
        self.stop_event=threading.Event()
        self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()

    def run(self):
        camera=renderer=None
        phase="opening"
        try:
            camera=cv2.VideoCapture(self.camera,cv2.CAP_DSHOW)
            if not camera.isOpened():
                camera.release()
                camera=cv2.VideoCapture(self.camera,cv2.CAP_MSMF)
            if not camera.isOpened():
                raise RuntimeError("无法打开摄像头，请确认系统权限，或关闭正在占用摄像头的程序。")
            camera.set(cv2.CAP_PROP_FRAME_WIDTH,640)
            camera.set(cv2.CAP_PROP_FRAME_HEIGHT,480)
            renderer=MaskRenderer(ASSETS)
            motion=FaceMotion(grace=.42)
            opts=mp.tasks.vision.FaceLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_buffer=(ASSETS/"face_landmarker.task").read_bytes()),
                running_mode=mp.tasks.vision.RunningMode.VIDEO,num_faces=1,min_face_detection_confidence=.43,
                min_face_presence_confidence=.42,min_tracking_confidence=.43,output_facial_transformation_matrixes=True)
            custom={}
            selected=-1
            old_request=-1
            old_config=None
            reset=-1
            neutral=None
            samples=[]
            tracker=None
            start=time.monotonic()
            previous_stamp=-1
            last=start
            fps=0.
            failures=0
            phase="live"
            with mp.tasks.vision.FaceLandmarker.create_from_options(opts) as detector:
                while not self.stop_event.is_set():
                    ok,frame=camera.read()
                    if not ok:
                        failures+=1
                        if failures>12:
                            raise RuntimeError("摄像头停止提供画面。")
                        time.sleep(.04)
                        continue
                    failures=0
                    now=time.monotonic()
                    t=now-start
                    fps=.88*fps+.12/max(now-last,.001)
                    last=now
                    config=self.settings
                    library=self.library
                    axis,threshold=config["axis"],config["threshold"]
                    if old_config!=(axis,threshold):
                        tracker=Gesture(threshold,8 if axis==0 else 7,.25)
                        old_config=(axis,threshold)
                    if config["reset"]!=reset:
                        reset=config["reset"]
                        samples=[]
                        neutral=None
                        tracker=Gesture(threshold,8 if axis==0 else 7,.25)
                    if config["request"]!=old_request:
                        old_request=config["request"]
                        selected=config["selected"]%len(library)
                    frame=cv2.flip(frame,1)
                    if frame.shape[1]>800:
                        frame=cv2.resize(frame,(800,round(800*frame.shape[0]/frame.shape[1])))
                    rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
                    stamp=max(previous_stamp+1,round(t*1000))
                    previous_stamp=stamp
                    result=detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB,data=rgb),stamp)
                    points=result.face_landmarks[0] if result.face_landmarks else None
                    matrix=result.facial_transformation_matrixes[0] if points is not None else None
                    anchors,rotation,status=motion.update(frame,points,matrix,t)
                    degrees=None
                    if points is not None:
                        v=rotation[:,2]
                        angles=np.degrees([math.atan2(v[0],v[2]),math.atan2(v[1],v[2])])
                        if neutral is None:
                            samples.append(angles)
                            if len(samples)>=16:
                                neutral=np.median(samples,axis=0)
                        if neutral is not None:
                            degrees=float((angles-neutral)[axis])
                    event=tracker.update(degrees if config["gestures"] else None,t)
                    if event:
                        selected=(selected+event*(1 if axis==0 else -1))%len(library)
                    selected%=len(library)
                    asset=library[selected]
                    warning=None
                    if anchors is not None:
                        if "builtin" in asset:
                            frame=renderer.draw(frame,anchors,rotation,asset["builtin"])
                        else:
                            try:
                                ident=asset["id"]
                                if ident not in custom:
                                    if asset["kind"]=="glb":
                                        idx=len(renderer.models)
                                        renderer.models.append(renderer.read_model(asset["path"],normalize=True))
                                        custom[ident]=idx
                                    else:
                                        with Image.open(asset["path"]) as im:
                                            rgba=np.asarray(im.convert("RGBA"))
                                        bgra=cv2.cvtColor(rgba,cv2.COLOR_RGBA2BGRA).astype(np.float32)
                                        bgra[:,:,:3]*=bgra[:,:,3:4]/255
                                        custom[ident]=bgra
                                if asset["kind"]=="glb":
                                    frame=renderer.draw(frame,anchors,rotation,custom[ident])
                                else:
                                    frame=overlay_png(frame,custom[ident],anchors)
                            except (OSError,ValueError,TypeError,IndexError,KeyError,RuntimeError):
                                warning="该素材无法渲染，请检查导入格式。"
                    self.frames.append(dict(frame=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB),fps=fps,status=status,
                                            degrees=degrees,returning=bool(tracker.travel),selected=selected,request=old_request,error=warning))
        except Exception as exc:
            self.frames.append({"fatal":str(exc),"phase":phase})
        finally:
            if camera is not None:
                camera.release()
            if renderer is not None:
                renderer.ctx.release()
