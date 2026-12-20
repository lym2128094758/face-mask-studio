import argparse
import ctypes
import json
import time
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox

from PIL import Image, ImageGrab, ImageTk
from studio_core import ASSETS, CameraSession, Library

BG="#0d111a"
PANEL="#151c29"
LIFT="#1b2536"
BORDER="#27374a"
TEXT="#eff4fa"
MUTED="#a1afc2"
ACCENT="#79e1c2"
DARK_TEXT="#0b2723"
FONT="Microsoft YaHei UI"


def text(parent,label,size=10,color=TEXT,fill=None,bold=False):
    return tk.Label(parent,text=label,font=(FONT,size,"bold" if bold else "normal"),
                    fg=color,bg=fill or parent["bg"],anchor="w",borderwidth=0)


def button(parent,label,action,primary=False,width=None):
    bg=ACCENT if primary else LIFT
    color=DARK_TEXT if primary else TEXT
    options={"width":width} if width else {}
    return tk.Button(parent,text=label,command=action,font=(FONT,10,"bold"),fg=color,bg=bg,
                     activeforeground=color,activebackground="#95ebd1" if primary else "#2b3c53",
                     cursor="hand2",relief="flat",bd=0,padx=12,pady=8,highlightthickness=0,**options)


class Studio:
    def __init__(self,root):
        self.root=root
        self.root.title("变脸工作台")
        self.root.geometry("1180x790")
        self.root.minsize(950,700)
        self.root.configure(bg=BG)
        self.library=Library()
        self.selected=0
        self.session=None
        self.settings={"axis":0,"threshold":28,"gestures":True,"reset":0,"request":0,"selected":0}
        self.thresholds=[28,20]
        self.preview_image=None
        self.hero_image=None
        self.current_frame=None
        self.last_status=None
        self.camera_showing=False
        self.cards=[]
        self._layout()
        for key,callback in (("<Left>",lambda _:self.step(-1)),("<Right>",lambda _:self.step(1)),
                             ("<F5>",lambda _:self.toggle_camera()),("<Escape>",lambda _:self.stop_camera())):
            self.root.bind(key,callback)
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(32,self.update)

    def _layout(self):
        header=tk.Frame(self.root,bg=BG)
        header.pack(fill="x",padx=28,pady=(19,15))
        text(header,"变脸工作台",24,bold=True).pack(side="left")
        self.cam_status=text(header,"●  摄像头关闭",10,MUTED)
        self.cam_status.pack(side="right",pady=(7,0))
        main=tk.Frame(self.root,bg=BG)
        main.pack(fill="both",expand=True,padx=28,pady=(0,18))
        main.columnconfigure(0,weight=1,minsize=530)
        main.columnconfigure(1,weight=0,minsize=316)
        main.rowconfigure(0,weight=1)
        left=tk.Frame(main,bg=PANEL,highlightthickness=1,highlightbackground=BORDER)
        left.grid(row=0,column=0,sticky="nsew",padx=(0,15))
        controls=tk.Frame(left,bg=PANEL)
        controls.pack(fill="x",padx=17,pady=13)
        self.camera_button=button(controls,"开启摄像头",self.toggle_camera,True,11)
        self.camera_button.pack(side="left")
        button(controls,"上一个",lambda:self.step(-1)).pack(side="left",padx=(10,5))
        button(controls,"下一个",lambda:self.step(1)).pack(side="left",padx=5)
        self.fps=text(controls,"",9,MUTED)
        self.fps.pack(side="right")
        self.view=tk.Canvas(left,bg="#101724",bd=0,highlightthickness=0)
        self.view.pack(fill="both",expand=True,padx=17)
        self.view.bind("<Configure>",lambda _:self.draw())
        footer=tk.Frame(left,bg=PANEL)
        footer.pack(fill="x",padx=18,pady=(8,12))
        self.track=text(footer,"选一款脸谱，再开启摄像头。",10,MUTED)
        self.track.pack(anchor="w",pady=(3,9))
        motion=tk.Frame(footer,bg=PANEL)
        motion.pack(fill="x")
        self.mode=tk.StringVar(value="转头")
        self.mode_buttons=[]
        for name,axis in (("转头",0),("点头",1),("关闭体感",2)):
            chip=button(motion,name,lambda v=axis:self.set_mode(v))
            chip.pack(side="left",padx=(0,6))
            self.mode_buttons.append(chip)
        button(motion,"正脸校准",self.recenter).pack(side="right")
        slider=tk.Frame(footer,bg=PANEL)
        slider.pack(fill="x",pady=(9,0))
        text(slider,"触发角度",9,MUTED).pack(side="left",padx=(0,10))
        self.angle_value=text(slider,"28°",10,ACCENT,bold=True)
        self.angle_value.pack(side="right",padx=(9,0))
        self.slider=tk.Scale(slider,from_=12,to=42,orient="horizontal",command=self.change_threshold,showvalue=False,
                             bg=PANEL,fg=TEXT,activebackground=ACCENT,troughcolor=BORDER,sliderrelief="flat",
                             bd=0,highlightthickness=0,sliderlength=16,width=11,cursor="hand2")
        self.slider.set(28)
        self.slider.pack(side="left",fill="x",expand=True)
        side=tk.Frame(main,bg=PANEL,width=316,highlightthickness=1,highlightbackground=BORDER)
        side.grid(row=0,column=1,sticky="nsew")
        side.pack_propagate(False)
        rail=tk.Frame(side,bg=PANEL)
        rail.pack(fill="x",padx=15,pady=(15,10))
        text(rail,"脸谱库",17,bold=True).pack(side="left")
        button(rail,"＋ 导入素材",self.import_asset).pack(side="right")
        self.list_canvas=tk.Canvas(side,bg=PANEL,bd=0,highlightthickness=0)
        scroll=tk.Scrollbar(side,command=self.list_canvas.yview,bd=0)
        self.list_canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right",fill="y",pady=(0,12))
        self.list_canvas.pack(fill="both",expand=True,padx=(12,2),pady=(0,8))
        self.card_space=tk.Frame(self.list_canvas,bg=PANEL)
        self.scroll_window=self.list_canvas.create_window((0,0),window=self.card_space,anchor="nw")
        self.card_space.bind("<Configure>",lambda _:self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all")))
        self.list_canvas.bind("<Configure>",lambda e:self.list_canvas.itemconfigure(self.scroll_window,width=e.width))
        self.list_canvas.bind("<MouseWheel>",self.wheel)
        self.count=text(side,"",9,MUTED)
        self.count.pack(fill="x",padx=15,pady=(0,14),side="bottom")
        self.set_mode(0)
        self.rebuild_library()

    def wheel(self,event):
        self.list_canvas.yview_scroll(-int(event.delta/120),"units")

    def rebuild_library(self):
        for child in self.card_space.winfo_children():
            child.destroy()
        self.cards=[]
        for index,asset in enumerate(self.library.assets):
            frame=tk.Frame(self.card_space,bg=LIFT,highlightthickness=1,highlightbackground=BORDER,height=68)
            frame.pack(fill="x",pady=(0,7),padx=(0,3))
            frame.pack_propagate(False)
            thumb=tk.Label(frame,text="3D",bg="#26384c",fg=ACCENT,font=(FONT,11,"bold"),width=6)
            if asset.get("thumb"):
                try:
                    with Image.open(asset["thumb"]) as original:
                        im=original.convert("RGBA")
                    im.thumbnail((51,51),Image.Resampling.LANCZOS)
                    tile=Image.new("RGBA",(58,54),"#202c3f")
                    tile.alpha_composite(im,((58-im.width)//2,(54-im.height)//2))
                    thumb.image=ImageTk.PhotoImage(tile)
                    thumb.configure(image=thumb.image,width=58,height=54)
                except (OSError,ValueError):
                    pass
            thumb.pack(side="left",padx=(8,9),pady=4)
            copy=tk.Frame(frame,bg=LIFT)
            copy.pack(side="left",fill="both",expand=True,pady=11)
            name=text(copy,asset["name"][:15],10,TEXT,bold=True)
            name.pack(fill="x")
            label="内置 3D 模型" if "builtin" in asset else ("透明 PNG" if asset["kind"]=="png" else "自定义 3D 模型")
            hint=text(copy,label,8,MUTED)
            hint.pack(fill="x",pady=(3,0))
            mark=text(frame,"●",10,ACCENT)
            mark.pack(side="right",padx=(1,9))
            for widget in (frame,thumb,copy,name,hint,mark):
                widget.bind("<Button-1>",lambda _,i=index:self.select(i))
                widget.bind("<MouseWheel>",self.wheel)
                if "file" in asset:
                    widget.bind("<Button-3>",lambda e,i=index:self.asset_menu(e,i))
            self.cards.append((frame,copy,name,hint,mark))
        self.count.configure(text=f"{len(self.cards)} 款素材   ·   支持 GLB / 透明 PNG")
        self.highlight()

    def highlight(self):
        for i,(card,copy,name,hint,mark) in enumerate(self.cards):
            active=i==self.selected
            fill="#193731" if active else LIFT
            card.configure(bg=fill,highlightbackground=ACCENT if active else BORDER)
            for child in (copy,name,hint,mark):
                child.configure(bg=fill)
            mark.configure(fg=ACCENT if active else fill)

    def set_mode(self,axis):
        for i,chip in enumerate(self.mode_buttons):
            chip.configure(bg=ACCENT if axis==i else LIFT,fg=DARK_TEXT if axis==i else TEXT,
                           activebackground="#95ebd1" if axis==i else "#2b3c53")
        self.settings=dict(self.settings,gestures=axis<2)
        if axis<2:
            self.settings=dict(self.settings,axis=axis,threshold=self.thresholds[axis])
            self.slider.configure(state="normal")
            self.slider.set(self.thresholds[axis])
            self.angle_value.configure(text=f"{self.thresholds[axis]}°")
        else:
            self.slider.configure(state="disabled")
        self.sync()

    def change_threshold(self,value):
        if not self.settings["gestures"]:
            return
        threshold=round(float(value))
        self.thresholds[self.settings["axis"]]=threshold
        self.settings=dict(self.settings,threshold=threshold)
        self.angle_value.configure(text=f"{threshold}°")
        self.sync()

    def sync(self):
        if self.session:
            self.session.settings=self.settings

    def recenter(self):
        self.settings=dict(self.settings,reset=self.settings["reset"]+1)
        self.sync()
        self.track.configure(text="请暂时保持正脸，正在重新校准。")

    def select(self,index):
        self.selected=index%len(self.library.assets)
        self.settings=dict(self.settings,selected=self.selected,request=self.settings["request"]+1)
        self.sync()
        self.highlight()
        if not self.camera_showing:
            self.draw()

    def step(self,direction):
        self.select(self.selected+direction)

    def import_asset(self):
        file=filedialog.askopenfilename(parent=self.root,title="导入 3D 模型或透明 PNG",
                                        filetypes=[("脸谱素材","*.glb *.png"),("3D 模型","*.glb"),("透明 PNG","*.png")])
        if not file:
            return
        try:
            self.library.add(Path(file))
            if self.session:
                self.session.library=tuple(self.library.assets)
            self.rebuild_library()
            self.select(len(self.library.assets)-1)
        except (OSError,ValueError) as exc:
            messagebox.showerror("无法导入",str(exc),parent=self.root)

    def asset_menu(self,event,index):
        menu=tk.Menu(self.root,tearoff=False)
        menu.add_command(label="从脸谱库移除",command=lambda:self.remove_asset(index))
        menu.tk_popup(event.x_root,event.y_root)

    def remove_asset(self,index):
        self.library.remove(self.library.assets[index])
        if self.session:
            self.session.library=tuple(self.library.assets)
        self.selected=min(self.selected,len(self.library.assets)-1)
        self.rebuild_library()
        self.select(self.selected)

    def toggle_camera(self):
        if self.session is not None:
            self.stop_camera()
            return
        self.settings=dict(self.settings,selected=self.selected,request=self.settings["request"]+1)
        self.session=CameraSession(self.library.assets,self.settings)
        self.cam_status.configure(text="●  正在开启摄像头",fg=ACCENT)
        self.camera_button.configure(text="关闭摄像头")
        self.track.configure(text="请稍等，正在启动摄像头和 3D 渲染。")

    def stop_camera(self):
        if self.session is None:
            return
        session=self.session
        session.stop()
        self.camera_button.configure(state="disabled")
        def finish():
            if session.thread.is_alive():
                self.root.after(50,finish)
                return
            self.session=None
            self.camera_showing=False
            self.current_frame=None
            self.cam_status.configure(text="●  摄像头关闭",fg=MUTED)
            self.camera_button.configure(text="开启摄像头",state="normal")
            self.track.configure(text="选一款脸谱，再开启摄像头。")
            self.fps.configure(text="")
            self.draw()
        finish()

    def close(self):
        if self.session:
            self.session.stop()
        self.root.destroy()

    def draw(self):
        c=self.view
        w,h=max(c.winfo_width(),2),max(c.winfo_height(),2)
        c.delete("all")
        if w<10 or h<10:
            return
        if self.camera_showing and self.current_frame is not None:
            im=Image.fromarray(self.current_frame)
            im.thumbnail((w,h),Image.Resampling.BILINEAR)
            self.preview_image=ImageTk.PhotoImage(im)
            c.create_image(w//2,h//2,image=self.preview_image)
            return
        for i in range(6):
            x=i*max(14,w/22)
            c.create_oval(w*.50-h*.38-x*.5,h*.48-h*.38-x*.5,w*.50+h*.38+x*.5,h*.48+h*.38+x*.5,
                          outline=("#214640" if i==0 else "#1a2e39"))
        asset=self.library.assets[self.selected]
        path=asset.get("thumb")
        if path and path.is_file():
            try:
                if "builtin" in asset:
                    path=ASSETS/"previews"/f"{asset['id']}.png"
                with Image.open(path) as original:
                    im=original.convert("RGBA")
                size=min(round(h*.72),round(w*.68),360)
                scale=size/max(im.size)
                im=im.resize(tuple(max(1,round(p*scale)) for p in im.size),Image.Resampling.LANCZOS)
                self.hero_image=ImageTk.PhotoImage(im)
                c.create_image(w//2,round(h*.47),image=self.hero_image)
            except (OSError,ValueError):
                pass
        else:
            c.create_text(w//2,h*.43,text="GLB",fill=ACCENT,font=(FONT,32,"bold"))
        c.create_text(18,h-19,anchor="sw",text=asset["name"],fill=TEXT,font=(FONT,16,"bold"))
        c.create_text(w-19,17,anchor="ne",text="3D 脸谱" if asset["kind"]=="glb" else "透明特效",
                      fill=ACCENT,font=(FONT,10,"bold"))

    def update(self):
        if self.session is not None and self.session.frames and not self.session.stop_event.is_set():
            try:
                sample=self.session.frames.pop()
            except IndexError:
                sample=None
            if sample and "fatal" in sample:
                self.stop_camera()
                messagebox.showerror("摄像头无法启动或中断",sample["fatal"],parent=self.root)
            elif sample:
                self.camera_showing=True
                self.current_frame=sample["frame"]
                self.cam_status.configure(text="●  摄像头已开启",fg=ACCENT)
                self.fps.configure(text=f"{sample['fps']:.0f} FPS")
                if sample.get("request")==self.settings["request"] and sample["selected"]!=self.selected:
                    self.selected=sample["selected"]%len(self.library.assets)
                    self.highlight()
                status=sample["status"]
                if sample["error"]:
                    label=sample["error"]
                elif sample["returning"]:
                    label="已达到门槛，回正即可切换"
                elif status=="optical_flow":
                    label="关键点暂时丢失，正在使用光流补位"
                elif status=="lost":
                    label="未检测到脸，请面向摄像头"
                elif sample["degrees"] is None:
                    label="请保持正脸，正在校准"
                elif not self.settings["gestures"]:
                    label="人脸已跟踪，体感切换关闭"
                else:
                    angle=sample["degrees"]
                    label=f"已跟踪   ·   当前偏转 {angle:+.0f}°   ·   达到门槛后回正切换"
                self.track.configure(text=label)
                self.draw()
        self.root.after(32,self.update)


def main():
    parser=argparse.ArgumentParser(description="变脸工作台")
    parser.add_argument("--ui-proof",type=Path,help=argparse.SUPPRESS)
    parser.add_argument("--camera-proof",type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.camera_proof:
        assets=Library().assets
        session=CameraSession(assets,{"axis":0,"threshold":28,"gestures":True,"reset":0,"request":0,"selected":0})
        stop_at=time.monotonic()+12
        frames=faces=0
        errors=[]
        try:
            while time.monotonic()<stop_at and frames<45:
                if session.frames:
                    report=session.frames.pop()
                    if "fatal" in report:
                        errors.append(report["fatal"])
                        break
                    frames+=1
                    faces+=int(report["status"]=="detected")
                time.sleep(.01)
        finally:
            session.stop()
            session.thread.join(timeout=3)
        args.camera_proof.write_text(json.dumps({"frames":frames,"face_frames":faces,"errors":errors},ensure_ascii=False),encoding="utf-8")
        raise SystemExit(0 if frames and not errors else 1)
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError,OSError):
        pass
    root=tk.Tk()
    icon=ASSETS/"studio.ico"
    if icon.exists():
        root.iconbitmap(default=str(icon))
    Studio(root)
    if args.ui_proof:
        def save_proof():
            x,y=root.winfo_rootx(),root.winfo_rooty()
            ImageGrab.grab(bbox=(x,y,x+root.winfo_width(),y+root.winfo_height())).save(args.ui_proof)
            root.destroy()
        root.after(850,save_proof)
    root.mainloop()


if __name__=="__main__":
    main()
