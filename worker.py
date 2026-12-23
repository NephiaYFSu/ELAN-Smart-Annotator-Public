"""Child process for decoding and scanning. Parent app may terminate it at any time."""
import sys,json,base64,traceback
def send(kind,value):
    print('ELAN_EVENT '+json.dumps([kind,value],ensure_ascii=True,separators=(',',':')),flush=True)
def video_reader(path):
    import cv2
    cap=cv2.VideoCapture(path)
    try:
        if not cap.isOpened(): raise ValueError('Cannot open video')
        def frame(t):
            cap.set(cv2.CAP_PROP_POS_MSEC,t)
            ok,data=cap.read()
            if not ok:send('frame_end',t);return
            h,w=data.shape[:2]; scale=min(1,680/w,340/h)
            fps=cap.get(cv2.CAP_PROP_FPS)
            reported=cap.get(cv2.CAP_PROP_POS_MSEC)
            actual=round(reported) if reported>0 or t==0 else int(t)
            frame_ms=max(1,round(1000/fps)) if fps>0 else 40
            new_w,new_h=max(1,int(w*scale)),max(1,int(h*scale))
            data=cv2.resize(data,(new_w,new_h))
            ok,jpeg=cv2.imencode('.jpg',data,[cv2.IMWRITE_JPEG_QUALITY,90])
            if not ok: raise ValueError('Cannot encode preview')
            send('frame',dict(t=t,decoded_ms=actual,frame_ms=frame_ms,w=w,h=h,width=new_w,height=new_h,image=base64.b64encode(jpeg).decode('ascii')))
        frame(0)
        for line in sys.stdin:
            try:frame(int(line.strip()))
            except Exception as e:send('error',str(e));break
    finally:cap.release()
def main():
    if sys.argv[1]=='preview': video_reader(sys.argv[2])
    elif sys.argv[1]=='scan':
        from scan import scan_video
        roi=json.loads(sys.argv[3])
        send('done',scan_video(sys.argv[2],roi,lambda a,b:send('progress',[a,b])))
    else: raise ValueError('Unknown worker mode')
if __name__=='__main__':
    try:main()
    except Exception as e:
        send('error',str(e))
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)
