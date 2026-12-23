import os
os.environ['YOLO_OFFLINE']='true'
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from pathlib import Path
import threading, queue, json, subprocess, sys, base64, io
from elan_export import export_eaf
from scan import save_session

class App:
    def __init__(self,root):
        self.root=root; root.title('ELAN Smart Annotator — public edition'); root.geometry('1040x690'); root.minsize(820,570)
        self.rows=[]; self.tracks={}; self.video=None; self.template=None; self.cap=None; self.current=None; self.playing=False; self.q=queue.Queue(); self.session=None
        self.workers={}; self.token=0; self.phase='idle';self.roi=None;self.drag_start=None;self.frame_info=None;self.request_pending=False;self.desired_frame=None;self.decoded_time=None;self.frame_ms=40
        root.protocol('WM_DELETE_WINDOW',self.close)
        top=ttk.Frame(root,padding=8); top.pack(fill='x')
        for label,cb in [('1. Select video / Scan',self.choose_video),('Resume session',self.load),('2. Select EAF template',self.choose_eaf),('3. Export EAF',self.export)]:
            ttk.Button(top,text=label,command=cb).pack(side='left',padx=4)
        ttk.Button(top,text='Cancel scan / ROI',command=self.cancel).pack(side='left',padx=4)
        self.info=tk.StringVar(value='Local processing. Review each candidate before exporting.')
        ttk.Label(root,textvariable=self.info,wraplength=1050).pack(fill='x',padx=12)
        body=ttk.Panedwindow(root,orient=tk.HORIZONTAL); body.pack(fill='both',expand=True,padx=10,pady=8)
        left=ttk.Frame(body); right=ttk.Frame(body); body.add(left,weight=1); body.add(right,weight=3)
        self.table=ttk.Treeview(left,columns=('Tier','ID','Time','Status'),show='headings',height=10)
        for col,w in [('Tier',55),('ID',45),('Time',120),('Status',145)]: self.table.heading(col,text=col); self.table.column(col,width=w)
        self.table.pack(fill='both',expand=True); self.table.bind('<<TreeviewSelect>>',self.select)
        ttk.Button(left,text='Add missed candidate',command=self.add_missing).pack(fill='x',pady=4)
        ttk.Button(left,text='Merge duplicate tracks',command=self.merge).pack(fill='x',pady=4)
        ttk.Button(left,text='Exclude candidate',command=lambda:self.set_status('EXCLUDE')).pack(fill='x')
        ttk.Button(left,text='Reset to review',command=lambda:self.set_status('REVIEW')).pack(fill='x',pady=4)
        self.canvas=tk.Canvas(right,width=680,height=340,bg='#20242a',highlightthickness=0,cursor='crosshair')
        self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<ButtonPress-1>',self.roi_press);self.canvas.bind('<B1-Motion>',self.roi_drag);self.canvas.bind('<ButtonRelease-1>',self.roi_release)
        roi_buttons=ttk.Frame(right);roi_buttons.pack(fill='x')
        ttk.Button(roi_buttons,text='Use full frame',command=self.full_roi).pack(side='left',padx=4)
        ttk.Button(roi_buttons,text='Scan selected region',command=self.start_scan).pack(side='left')
        root.bind('<Escape>',lambda e:self.cancel())
        root.bind('<Return>',lambda e:self.start_scan() if self.phase=='roi' else None)
        self.seek=tk.DoubleVar(); self.slider=ttk.Scale(right,from_=0,to=1,variable=self.seek,command=self.render); self.slider.pack(fill='x')
        controls=ttk.Frame(right); controls.pack(fill='x')
        ttk.Button(controls,text='Play / Pause',command=self.toggle).pack(side='left')
        ttk.Button(controls,text='Review from start',command=self.restart).pack(side='left')
        ttk.Button(controls,text='◀ Frame',command=lambda:self.step_frame(-1)).pack(side='left',padx=2)
        ttk.Button(controls,text='Frame ▶',command=lambda:self.step_frame(1)).pack(side='left',padx=2)
        self.time=tk.StringVar(value='0.000 s'); ttk.Label(controls,textvariable=self.time).pack(side='left',padx=12)
        fields=ttk.Frame(right,padding=4); fields.pack(fill='x')
        self.v={k:tk.StringVar() for k in ('start_ms','end_ms','label')}
        for i,(k,label) in enumerate([('start_ms','Start (ms)'),('end_ms','End (ms)'),('label','Custom label')]):
            ttk.Label(fields,text=label).grid(row=0,column=i,sticky='w')
            ttk.Entry(fields,textvariable=self.v[k],width=22 if k=='label' else 12).grid(row=1,column=i,padx=3)
        setters=ttk.Frame(right,padding=4);setters.pack(fill='x')
        ttk.Button(setters,text='Set start to frame',command=lambda:self.mark_boundary('start_ms')).pack(side='left',padx=4)
        ttk.Button(setters,text='Set end to frame',command=lambda:self.mark_boundary('end_ms')).pack(side='left',padx=4)
        self.quality=tk.StringVar(value='Select a track to inspect quality information.')
        ttk.Label(right,textvariable=self.quality,wraplength=700).pack(fill='x')
        btn=ttk.Frame(right,padding=4);btn.pack(fill='x')
        ttk.Button(btn,text='Approve interval',command=self.approve).pack(side='left',padx=4)
        ttk.Button(btn,text='Save edits',command=self.save_edits).pack(side='left',padx=4)
        ttk.Button(btn,text='Leave empty tier',command=lambda:self.set_status('MANUAL')).pack(side='left',padx=4)
        root.bind('<Control-s>',lambda e:self.save_edits())
        ttk.Label(right,text='Review the complete passage and correct proposed timing before approval.').pack(fill='x')
        root.after(100,self.poll)
    def choose_eaf(self):
        p=filedialog.askopenfilename(filetypes=[('ELAN','*.eaf')]); 
        if p: self.template=p; self.info.set('EAF template: '+Path(p).name)
    def _spawn(self,mode,args):
        self._stop(mode)
        self.token+=1;token=self.token
        kwargs={'stdin':subprocess.PIPE,'stdout':subprocess.PIPE,'stderr':subprocess.STDOUT,'text':True,'encoding':'utf-8','errors':'replace','bufsize':1}
        if os.name=='nt':kwargs['creationflags']=subprocess.CREATE_NO_WINDOW
        proc=subprocess.Popen([sys.executable,'-u',str(Path(__file__).with_name('worker.py')),mode,*args],**kwargs)
        self.workers[mode]=(token,proc)
        def listen():
            last=''
            try:
                for line in proc.stdout:
                    if line.startswith('ELAN_EVENT '):
                        try:k,v=json.loads(line[len('ELAN_EVENT '):]);self.q.put((mode,token,k,v))
                        except ValueError:pass
                    elif line.strip():last=line.strip()[:500]
            finally:
                code=proc.wait();self.q.put((mode,token,'exit',(code,last)))
        threading.Thread(target=listen,daemon=True).start()
    def _stop(self,mode):
        item=self.workers.pop(mode,None)
        if item:
            proc=item[1]
            if proc.poll() is None:
                try:proc.terminate()
                except OSError:pass
                def reap():
                    try:proc.wait(timeout=2)
                    except subprocess.TimeoutExpired:
                        try:proc.kill();proc.wait()
                        except OSError:pass
                threading.Thread(target=reap,daemon=True).start()
    def choose_video(self):
        if self.phase in ('loading','roi','scanning'):return messagebox.showinfo('Busy','Finish or cancel the current scan first.')
        if self.rows and not messagebox.askyesno('New session','Start a new session? Saved review data remains in the previous session file.'): return
        p=filedialog.askopenfilename(filetypes=[('Video','*.mp4 *.avi *.mov *.mkv'),('All','*.*')])
        if not p:return
        try:
            session=str(Path(p).with_suffix('.annotation-session.json'))
            if Path(session).exists() and messagebox.askyesno('Existing session','Resume the existing session?'):
                self.read_session(session);return
            if Path(session).exists():
                session=str(Path(p).with_suffix('.annotation-session-new.json'))
                if Path(session).exists():raise ValueError('A new session file already exists. Resume or rename it before scanning.')
            self.video=p;self.session=session;self.rows=[];self.tracks={};self.current=None;self.playing=False;self.roi=None;self.frame_info=None
            self.table.delete(*self.table.get_children());self.canvas.delete('all')
            self.phase='loading';self.info.set('Loading local video preview. You can cancel.')
            self.request_pending=True;self.desired_frame=None
            self._spawn('preview',[p])
        except Exception as e:self.phase='idle';messagebox.showerror('Error',str(e))
    def roi_press(self,e):
        if self.phase!='roi' or not self.frame_info:return
        self.drag_start=(e.x,e.y);self.roi=None;self.canvas.delete('roi')
    def roi_drag(self,e):
        if self.phase!='roi' or self.drag_start is None:return
        x,y=self.drag_start;self.canvas.delete('roi');self.canvas.create_rectangle(x,y,e.x,e.y,outline='#29a8ff',width=3,tags='roi')
    def roi_release(self,e):
        if self.phase!='roi' or self.drag_start is None:return
        x,y=self.drag_start;self.drag_start=None
        d=self.frame_info;dw,dh=d['width'],d['height'];w,h=d['w'],d['h']
        x1,x2=sorted([max(0,min(dw,x)),max(0,min(dw,e.x))]);y1,y2=sorted([max(0,min(dh,y)),max(0,min(dh,e.y))])
        if x2-x1<5 or y2-y1<5:self.roi=None;self.info.set('Region too small. Select again.');return
        l,r=round(x1*w/dw),round(x2*w/dw);u,b=round(y1*h/dh),round(y2*h/dh)
        self.roi=(l,u,r-l,b-u);self.canvas.delete('roi');self.canvas.create_rectangle(x1,y1,x2,y2,outline='#29a8ff',width=3,tags='roi')
        self.info.set('Region selected. Click Scan selected region or press Enter.')
    def full_roi(self):
        if self.phase!='roi' or not self.frame_info:return
        d=self.frame_info;self.roi=(0,0,d['w'],d['h']);self.canvas.delete('roi');self.canvas.create_rectangle(1,1,d['width']-1,d['height']-1,outline='#29a8ff',width=3,tags='roi')
    def start_scan(self):
        if self.phase!='roi':return
        if not self.roi:return messagebox.showinfo('Region','Drag a region or choose Use full frame.')
        self._stop('preview');self.phase='scanning'
        self.info.set('Starting local scan; cancel at any time.')
        try:self._spawn('scan',[self.video,json.dumps(self.roi)])
        except Exception as e:self.phase='idle';messagebox.showerror('Error',str(e))
    def cancel(self):
        if self.phase not in ('loading','roi','scanning'):return
        self._stop('scan');self._stop('preview');self.request_pending=False;self.desired_frame=None;self.phase='idle';self.info.set('Scan cancelled. No EAF was written.')
    def close(self):
        self.playing=False
        for mode in list(self.workers):self._stop(mode)
        self.root.destroy()
    def poll(self):
        try:
            while True:
                mode,token,k,v=self.q.get_nowait()
                if mode not in self.workers or self.workers[mode][0]!=token:continue
                if k=='progress': self.info.set(f'Scanning {v[0]}/{v[1]} frames. Cancel at any time.')
                elif k=='done':
                    self.rows,self.tracks=v;self.phase='review';self.persist();self.open_video();self.refresh();self.info.set(f'Detected {len(self.rows)} candidate tracks. Review the intervals.')
                elif k=='frame':
                    self.request_pending=False;self.show_frame(v)
                    if self.phase=='loading':
                        self.phase='roi';self.info.set('Draw a region on the preview or choose the full frame. Then scan.')
                    elif self.phase=='review' and self.desired_frame is not None and self.desired_frame!=v['t']:
                        self.request_frame(self.desired_frame)
                elif k=='frame_end':
                    self.request_pending=False;self.decoded_time=None
                    if self.desired_frame is not None and self.desired_frame!=v:self.request_frame(self.desired_frame)
                elif k=='error':
                    self.phase='idle';self._stop(mode);self.info.set('Failed: '+str(v));messagebox.showerror('Error',str(v))
                elif k=='exit':
                    self.workers.pop(mode,None)
                    if self.phase in ('loading','scanning') and (mode=='scan' or self.phase=='loading'):
                        self.phase='idle';self.info.set(f'Worker exited ({v[0]})：{v[1]}')
                        if v[0]!=0:messagebox.showerror('Error',str(v[1]))
        except queue.Empty:pass
        except Exception as e:self.info.set('Interface error: '+str(e))
        self.root.after(100,self.poll)
    def load(self):
        if self.phase in ('loading','roi','scanning'):return
        p=filedialog.askopenfilename(filetypes=[('Session','*.json')])
        if p:
            try:self.read_session(p)
            except Exception as e:messagebox.showerror('Error',str(e))
    def read_session(self,p):
        d=json.loads(Path(p).read_text(encoding='utf-8'))
        if d.get('format')!=1: raise ValueError('Not a public-edition session file')
        self.session=p;self.video=d['video'];self.rows=d['rows'];self.tracks=d['tracks'];self.current=None;self.phase='review';self.open_video();self.refresh()
    def open_video(self):
        self.request_pending=True;self.desired_frame=None;self._spawn('preview',[self.video])
    def request_frame(self,t):
        self.desired_frame=int(t)
        if self.request_pending or 'preview' not in self.workers:return
        proc=self.workers['preview'][1]
        if proc.poll() is not None:return
        try:proc.stdin.write(str(int(t))+'\n');proc.stdin.flush();self.request_pending=True
        except OSError:self.info.set('Video worker stopped.')
    def show_frame(self,d):
        from PIL import Image,ImageTk,ImageDraw
        self.frame_info=d;self.decoded_time=d.get('decoded_ms',d['t']);self.frame_ms=d.get('frame_ms',40);im=Image.open(io.BytesIO(base64.b64decode(d['image']))).convert('RGB')
        if self.phase=='review' and self.current:
            pts=self.tracks.get(str(self.current['track_id']),[])
            if pts:
                p=min(pts,key=lambda x:abs(x[0]-self.decoded_time))
                if abs(p[0]-self.decoded_time)<350:
                    sx,sy=d['width']/d['w'],d['height']/d['h'];ImageDraw.Draw(im).rectangle((p[1]*sx,p[2]*sy,p[3]*sx,p[4]*sy),outline='yellow',width=3)
        img=ImageTk.PhotoImage(im);self.canvas.delete('all');self.canvas.create_image(0,0,image=img,anchor='nw');self.canvas.image=img
        self.time.set(f"{self.decoded_time/1000:.3f}s")
    def persist(self):
        if self.session:save_session(self.session,self.video,self.rows,self.tracks)
    def refresh(self):
        self.table.delete(*self.table.get_children()); p=0
        self.rows.sort(key=lambda r:(r['start_ms'],r['track_id']))
        for r in self.rows:
            if r['status']!='EXCLUDE': p+=1; tier=f'T{p}'
            else:tier='—'
            self.table.insert('', 'end',iid=str(r['track_id']),values=(tier,r['track_id'],f"{r['start_ms']/1000:.1f}–{r['end_ms']/1000:.1f}",r['status']))
        if self.current and self.table.exists(str(self.current['track_id'])):
            self.table.selection_set(str(self.current['track_id']))
    def select(self,event=None):
        sel=self.table.selection()
        if not sel:return
        self.playing=False;self.current=next(r for r in self.rows if str(r['track_id'])==sel[0])
        for k,v in self.v.items():v.set(self.current[k])
        a,b=self.current['start_ms'],self.current['end_ms']
        q=self.current.get('quality',{})
        if q:self.quality.set(f"Points: {q.get('points','–')} | Earlier recovered: {q.get('recovered_points','–')} | Max gap: {q.get('max_gap_ms','–')} ms")
        else:self.quality.set('No automatic quality summary for this candidate.')
        self.decoded_time=None
        self.slider.configure(from_=max(0,a-2500),to=b+1500);self.seek.set(max(0,a-500));self.render()
    def render(self,_=None):
        if self.phase!='review' or not self.current:return
        self.request_frame(int(self.seek.get()))
    def step_frame(self,direction):
        if not self.current:return
        self.playing=False
        t=max(float(self.slider.cget('from')),min(float(self.slider.cget('to')),self.seek.get()+direction*self.frame_ms))
        self.seek.set(t);self.render()
    def mark_boundary(self,which):
        if not self.current or self.decoded_time is None or self.request_pending:return
        self.playing=False;self.v[which].set(str(self.decoded_time))
    def toggle(self):
        if not self.current:return
        self.playing=not self.playing
        if self.playing:self.tick()
    def tick(self):
        if not self.playing:return
        t=self.seek.get()+100
        if t>float(self.slider.cget('to')):self.playing=False;return
        self.seek.set(t);self.render();self.root.after(100,self.tick)
    def restart(self):
        if self.current:self.playing=False;self.seek.set(max(0,self.current['start_ms']-500));self.render()
    def edited_row(self):
        if not self.current or self.phase!='review':raise ValueError('Select a candidate first')
        d=dict(self.current)
        d.update({k:v.get() for k,v in self.v.items()})
        d['start_ms']=int(d['start_ms']);d['end_ms']=int(d['end_ms'])
        if d['start_ms']<0 or d['end_ms']<=d['start_ms']:raise ValueError('Enter valid start and end times in milliseconds')
        return d
    def commit(self,d):
        # Validate before saving; roll back the in-memory row on write failure.
        if d['status']=='APPROVED' and not d['label'].strip(): raise ValueError('Enter a label before approval')
        old=dict(self.current)
        self.current.update(d)
        try:self.persist()
        except Exception:
            self.current.clear();self.current.update(old);raise
        self.refresh()
        self.info.set(f"Saved track {d['track_id']} ({d['status']}).")
    def save_edits(self):
        if not self.current or self.phase!='review':return
        try:
            d=self.edited_row()
            if any(d[k]!=self.current[k] for k in self.v): d['status']='REVIEW'
            self.commit(d)
        except Exception as e:messagebox.showerror('Could not save',str(e))
    def set_status(self,status):
        if not self.current or self.phase!='review':return
        try:
            d=self.edited_row();d['status']=status
            self.commit(d)
        except Exception as e:messagebox.showerror('Could not save',str(e))
    def approve(self):
        if not self.current:return
        try:
            d=self.edited_row();d['status']='APPROVED'
            if not d['label'].strip(): raise ValueError('Enter a custom label')
            if not messagebox.askyesno('Confirm','Approve this reviewed interval and label?'):return
            self.commit(d)
        except Exception as e:messagebox.showerror('Error',str(e))
    def add_missing(self):
        if self.phase!='review':return
        if not self.video:return
        a=simpledialog.askinteger('Missing person','Candidate start time (ms)',minvalue=0)
        if a is None:return
        b=simpledialog.askinteger('Missing person','Candidate end time (ms)',minvalue=a+4)
        if b is None:return
        ident=max([r['track_id'] for r in self.rows]+[0])+1
        self.rows.append(dict(track_id=ident,start_ms=a,end_ms=b,label='',status='MANUAL'))
        self.persist();self.refresh();self.table.selection_set(str(ident))
    def merge(self):
        if self.phase!='review':return
        if not self.current:return
        ident=simpledialog.askinteger('Merge','Enter the other track ID.')
        if ident is None or ident==self.current['track_id']:return
        other=next((r for r in self.rows if r['track_id']==ident),None)
        if not other:return messagebox.showerror('Error','Track not found')
        if not messagebox.askyesno('Merge','Merge duplicate track intervals? The merged candidate will require review.'):return
        a=self.current; a['start_ms']=min(a['start_ms'],other['start_ms']);a['end_ms']=max(a['end_ms'],other['end_ms']);a['status']='REVIEW';a['label']='';a.pop('quality',None)
        self.tracks[str(a['track_id'])]=sorted(self.tracks.get(str(a['track_id']),[])+self.tracks.get(str(ident),[]))
        other['status']='EXCLUDE';self.persist();self.refresh()
    def export(self):
        if self.phase!='review':return
        if not self.template: return messagebox.showwarning('EAF','Select an EAF template first.')
        if not self.rows:return
        if self.current:
            try:
                d=self.edited_row()
                if any(d[k]!=self.current[k] for k in self.v): d['status']='REVIEW'
                self.commit(d)
            except Exception as e:return messagebox.showerror('Review changes',str(e))
        new=filedialog.asksaveasfilename(defaultextension='.eaf',initialfile=Path(self.video).stem+'_reviewed.eaf',filetypes=[('ELAN','*.eaf')])
        if not new:return
        try:
            prefix=simpledialog.askstring('Tier prefix','Enter the tier prefix used in your template (e.g. T)',initialvalue='T',parent=self.root)
            if not prefix:return
            a,b=export_eaf(self.template,new,self.rows,prefix)
            messagebox.showinfo('Export complete',f'Exported {a} approved intervals across {b} reserved tiers. Unapproved tiers are empty. Original file unchanged.')
        except Exception as e:messagebox.showerror('Export failed',str(e))

if __name__=='__main__':
    root=tk.Tk();App(root);root.mainloop()
