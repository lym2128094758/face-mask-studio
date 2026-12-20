import json
import math
import struct

import cv2
import moderngl
import numpy as np


def source_points():
    points = []
    for x,y in ((-.46,.36),(.46,.36),(0,-.58)):
        depth = .20*x*x+.135*(y-.18)**2-.29*math.exp(-((x/.25)**2+((y-.02)/.43)**2))
        points.append((x,y,-depth))
    return np.array(points,np.float32)


LOCAL_ANCHORS = source_points()


class MaskRenderer:
    def __init__(self,folder):
        self.size = 384
        self.ctx = moderngl.create_standalone_context()
        self.ctx.enable(moderngl.DEPTH_TEST)
        self.program = self.ctx.program(vertex_shader="""
            #version 330
            uniform mat3 pose;
            uniform vec3 clip_x;
            uniform vec3 clip_y;
            in vec3 vertex;
            in vec3 normal;
            out vec3 facing;
            void main() {
                vec3 p=pose*vertex;
                facing=pose*normal;
                gl_Position=vec4(dot(clip_x, vec3(p.xy,1)),dot(clip_y,vec3(p.xy,1)),-p.z*.30,1);
            }
        """,fragment_shader="""
            #version 330
            uniform vec3 base;
            uniform vec3 emission;
            in vec3 facing;
            out vec4 out_color;
            void main() {
                vec3 n=normalize(facing);
                if (!gl_FrontFacing) n=-n;
                vec3 key=normalize(vec3(-.36,.61,1.));
                vec3 fill=normalize(vec3(.6,.18,1.));
                float light=.33+.57*max(0.,dot(n,key))+.20*max(0.,dot(n,fill));
                float sheen=.13*pow(max(0.,dot(n,normalize(vec3(-.15,.35,1.)))),13.);
                vec3 c=pow(clamp(base*light+emission*.55+sheen,0.,1.),vec3(1./2.2));
                out_color=vec4(c,1.);
            }
        """)
        self.fbo = self.ctx.simple_framebuffer((self.size,self.size),components=4)
        self.assets = json.loads((folder/"anchors.json").read_text(encoding="utf-8"))["assets"]
        self.models = [self.read_model(folder/a["model"]) for a in self.assets]

    def read_model(self,path,normalize=False):
        data = path.read_bytes()
        n = struct.unpack_from("<I",data,12)[0]
        doc = json.loads(data[20:20+n])
        blob = memoryview(data)[28+n:]
        def read_accessor(i):
            acc = doc["accessors"][i]
            view = doc["bufferViews"][acc["bufferView"]]
            kinds = {5123:"<u2",5125:"<u4",5126:"<f4"}
            cols = {"SCALAR":1,"VEC3":3}[acc["type"]]
            dtype = np.dtype(kinds[acc["componentType"]])
            offset = view.get("byteOffset",0)+acc.get("byteOffset",0)
            return np.ndarray((acc["count"],cols),dtype=dtype,buffer=blob,offset=offset,
                              strides=(view.get("byteStride",cols*dtype.itemsize),dtype.itemsize))
        positions_all=[read_accessor(p["attributes"]["POSITION"]) for mesh in doc["meshes"] for p in mesh["primitives"]]
        center=np.zeros(3,np.float32)
        scale=1.
        if normalize:
            lo=np.min([p.min(axis=0) for p in positions_all],axis=0)
            hi=np.max([p.max(axis=0) for p in positions_all],axis=0)
            center=(lo+hi)/2
            center[1]-=.15*(hi[0]-lo[0])/2.35
            center[2]=np.clip(hi[2]-.32*(hi[0]-lo[0])/2.35,lo[2],hi[2])
            scale=2.35/max(float(hi[0]-lo[0]),1e-5)
        pieces=[]
        for mesh in doc["meshes"]:
            for primitive in mesh["primitives"]:
                positions=(read_accessor(primitive["attributes"]["POSITION"])-center)*scale
                normals=read_accessor(primitive["attributes"]["NORMAL"])
                vertices=np.ascontiguousarray(np.column_stack((positions,normals)),dtype="f4")
                indices=np.ascontiguousarray(read_accessor(primitive["indices"]),dtype="u4")
                vao = self.ctx.vertex_array(self.program,[(self.ctx.buffer(vertices.tobytes()),"3f 3f","vertex","normal")],
                                            self.ctx.buffer(indices.tobytes()))
                mat=doc["materials"][primitive["material"]] if "material" in primitive else {}
                color=mat.get("pbrMetallicRoughness",{}).get("baseColorFactor",[1,1,1,1])
                emission=mat.get("emissiveFactor",[0,0,0])
                pieces.append((vao,tuple(color[:3]),tuple(emission)))
        return pieces

    def draw(self,frame,anchors,rotation,idx):
        if anchors is None:
            return frame
        span=float(np.linalg.norm(anchors[1]-anchors[0]))
        if span<10:
            return frame
        h,w=frame.shape[:2]
        size=max(90,min(round(span*4.5),max(w,h)*2))
        x,y=np.round(anchors.mean(axis=0)-size*.5).astype(int)
        dx0,dy0,dx1,dy1=max(0,x),max(0,y),min(w,x+size),min(h,y+size)
        if dx1<=dx0 or dy1<=dy0:
            return frame
        rotated=(LOCAL_ANCHORS @ rotation.T)[:,:2].astype(np.float32)
        if abs(cv2.contourArea(rotated))<.055:
            return frame
        transform=cv2.getAffineTransform(rotated,anchors.astype(np.float32))
        transform[:,2]-=[x,y]
        transform*=2/size
        transform[0,2]-=1
        transform[1,:]*=-1
        transform[1,2]+=1
        self.fbo.use()
        self.fbo.clear(0.,0.,0.,0.,depth=1.)
        self.program["pose"].write(np.ascontiguousarray(rotation.T,dtype="f4").tobytes())
        self.program["clip_x"].value=tuple(transform[0])
        self.program["clip_y"].value=tuple(transform[1])
        for vao,color,emission in self.models[idx]:
            self.program["base"].value=color
            self.program["emission"].value=emission
            vao.render()
        raw=self.fbo.read(components=4,alignment=1)
        rgba=np.frombuffer(raw,np.uint8).reshape(self.size,self.size,4)[::-1]
        patch=cv2.resize(rgba,(size,size),interpolation=cv2.INTER_LINEAR)[dy0-y:dy1-y,dx0-x:dx1-x]
        out=frame.copy()
        alpha=patch[:,:,3:4].astype(np.float32)/255
        background=out[dy0:dy1,dx0:dx1]
        background[:]=np.clip(patch[:,:,:3][:,:,::-1]+background*(1-alpha),0,255).astype(np.uint8)
        return out


class FaceMotion:
    def __init__(self,grace=.42):
        self.grace=grace
        self.previous=None
        self.last_seen=-10
        self.rotation=None
        self.anchors=None
        self.features=None

    def update(self,frame,points,matrix,seconds):
        gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
        h,w=gray.shape
        if points is not None:
            coords=np.array([(p.x*w,p.y*h) for p in points],np.float32)
            self.anchors=np.array([(coords[i]+coords[j])*.5 for i,j in ((33,133),(362,263),(13,14))])
            u,_,v=np.linalg.svd(np.array(matrix[:3,:3],np.float32))
            self.rotation=(u@v).astype(np.float32)
            region=np.zeros_like(gray)
            cv2.fillConvexPoly(region,cv2.convexHull(coords[:468]).astype(np.int32),255)
            self.features=cv2.goodFeaturesToTrack(gray,maxCorners=48,qualityLevel=.015,minDistance=5,mask=region)
            self.last_seen=seconds
            self.previous=gray
            return self.anchors,self.rotation,"detected"
        if self.previous is None or self.features is None or seconds-self.last_seen>self.grace:
            self.features=None
            return None,None,"lost"
        criteria=(cv2.TERM_CRITERIA_EPS|cv2.TERM_CRITERIA_COUNT,22,.03)
        options={"winSize":(21,21),"maxLevel":3,"criteria":criteria}
        next_pts,valid,_=cv2.calcOpticalFlowPyrLK(self.previous,gray,self.features,None,**options)
        if next_pts is None or valid is None:
            self.features=None
            return None,None,"lost"
        back,back_valid,_=cv2.calcOpticalFlowPyrLK(gray,self.previous,next_pts,None,**options)
        if back is None or back_valid is None:
            self.features=None
            return None,None,"lost"
        consistent=(valid.ravel()>0)&(back_valid.ravel()>0)&(np.linalg.norm((self.features-back).reshape(-1,2),axis=1)<1.8)
        before=self.features[consistent].reshape(-1,2)
        after=next_pts[consistent].reshape(-1,2)
        if len(after)>=8:
            move,inliers=cv2.estimateAffinePartial2D(before,after,method=cv2.RANSAC,ransacReprojThreshold=2.6)
            if move is not None and inliers.sum()>=8 and .8<np.linalg.norm(move[0,:2])<1.22:
                self.anchors=cv2.transform(self.anchors[None],move)[0]
                self.features=after[inliers.ravel()>0].reshape(-1,1,2)
                self.previous=gray
                return self.anchors,self.rotation,"optical_flow"
        self.features=None
        return None,None,"lost"
