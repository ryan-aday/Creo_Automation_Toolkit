"""Desktop launcher for Creo Assembly Mass Report v5.4. Python 3.10+."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import json, sys, subprocess, threading, queue, tempfile, os
from pathlib import Path

BASE = Path(__file__).resolve().parent

def command(mode, config, source='', assembly='', output='', export=False, overwrite=False, preview=False, excel=''):
    scripts = {'Mass report':'creo_assembly_mass_report.py','Visio':'visio_tree_export.py','Harness':'harness_mass_report.py','COM diagnostics':'visio_tree_export.py'}
    args = [sys.executable, '-u', str(BASE/scripts[mode])]
    if mode == 'COM diagnostics': return args + ['--diagnose-com']
    if mode != 'Mass report':
        if not source: raise ValueError('Select an existing report JSON or XLSX.')
        args += [source]
    args += ['--config', str(config)]
    if mode == 'Mass report':
        if assembly: args += ['--assembly', assembly]
        if output: args += ['--output', output]
    elif mode == 'Visio':
        if output: args += ['--output', output]
        if preview: args += ['--preview-only']
    else:
        if output: args += ['--json-output', output]
        if excel: args += ['--excel', excel]
        if export: args += ['--export-xml']
        if overwrite: args += ['--overwrite-xml']
    return args

class GUI(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Creo | Assembly Mass Report'); self.geometry('1050x780'); self.minsize(800,600)
        self.cfg_path=BASE/'config.example.json'; self.events=queue.Queue(); self.proc=None; self.running=False
        self.vars={}; self.config={}; self.column_defaults=json.loads(self.cfg_path.read_text(encoding='utf-8'))['column_order']
        bar=ttk.Frame(self,padding=10); bar.pack(fill='x')
        ttk.Label(bar,text='Assembly reporting workstation',font=('Segoe UI',17,'bold')).pack(side='left')
        ttk.Button(bar,text='Load config',command=self.load).pack(side='right'); ttk.Button(bar,text='Save config as',command=self.save).pack(side='right')
        self.pathlabel=ttk.Label(self); self.pathlabel.pack(fill='x',padx=12)
        self.tabs=ttk.Notebook(self); self.tabs.pack(fill='both',expand=True,padx=10,pady=5)
        self.run_tab=self.tab('Run'); self.general=self.tab('Creo & report'); self.cat=self.tab('Categories'); self.cols=self.tab('Column order'); self.desc=self.tab('Descriptors'); self.vis=self.tab('Visio'); self.har=self.tab('Harness'); self.advanced=self.tab('Advanced JSON')
        self.field(self.run_tab,'mode','Workflow', 'Mass report', choices=['Mass report','Visio','Harness','COM diagnostics'])
        self.field(self.run_tab,'assembly','Assembly name (blank = active Creo model)')
        self.field(self.run_tab,'source','Existing report JSON / XLSX',browse='open')
        self.field(self.run_tab,'output','Output override (XLSX / VSDX / JSON by workflow)',browse='save')
        self.field(self.run_tab,'excel','Harness workbook to update (optional)',browse='open')
        for key,label in [('preview','Visio preview only'),('export','Export harness XML from Creo'),('overwrite','Overwrite existing harness XML')]: self.field(self.run_tab,key,label,False)
        ttk.Label(self.run_tab,text='Mass report uses the settings in the other tabs. Standalone workflows use the existing report.').pack(anchor='w',pady=8)
        for key,label,default in [('host','CREOSON host','localhost'),('port','CREOSON port',9056),('creo_version','Creo major version',11),('report_unit','Report mass unit (blank = automatic)',''),('high_mass_warning','High mass warning',50.0),('thumbnail_dir','Thumbnail folder',''),('thumbnails','Export thumbnails',True),('include_skeletons','Include skeletons',False),('summary_pie','Create Categories pie chart sheet',True),('revision_parameters','Revision parameters (comma separated)','PTC_WM_REVISION, REVISION, REV')]: self.field(self.general,key,label,default,browse='dir' if key=='thumbnail_dir' else None)
        ttk.Label(self.cat,text='Category rules (JSON). Index rules take priority; longest prefix wins.').pack(anchor='w'); self.cattext=self.editor(self.cat)
        ttk.Label(self.cols,text='Select a column and move it. All columns remain included.').pack(anchor='w'); self.list=tk.Listbox(self.cols,exportselection=False); self.list.pack(side='left',fill='both',expand=True)
        controls=ttk.Frame(self.cols); controls.pack(side='left',fill='y',padx=10)
        for label,delta in [('Move up',-1),('Move down',1),('Move first',-999),('Move last',999)]: ttk.Button(controls,text=label,command=lambda d=delta:self.move(d)).pack(fill='x',pady=3)
        ttk.Button(controls,text='Reset order',command=lambda:self.setcols(self.column_defaults)).pack(fill='x')
        for key,label,default in [('path','Reference workbook',''),('sheet','Worksheet','Parts'),('substring_column','Filename substring header','Filename Substring'),('descriptor_columns','Descriptor headers (comma separated)','Descriptor')]: self.field(self.desc,'desc.'+key,label,default,browse='open' if key=='path' else None)
        for key,label,default in [('enabled','Integrated Visio export',True),('output','Visio output path',''),('high_value_substrings','High-value substrings (comma separated)',''),('match_workspace_drawings','Match workspace drawings',True),('include_images','Include thumbnails',True),('include_ancestors','Retain ancestor assemblies',True),('visible','Show Visio',False),('create_svg_preview','Write SVG preview',True),('create_tree_spec','Write tree JSON',True),('progid','COM ProgID override',''),('use_running_instance','Attach to running Visio',False)]: self.field(self.vis,'visio.'+key,label,default,browse='save' if key=='output' else None)
        ttk.Label(self.har,text='Harness settings (JSON). Review cosmetic assumptions before running.').pack(anchor='w'); self.hartext=self.editor(self.har)
        ttk.Label(self.advanced,text='Other configuration keys (JSON). Dedicated tabs override their own fields.').pack(anchor='w'); self.raw=self.editor(self.advanced)
        bottom=ttk.Frame(self,padding=10); bottom.pack(fill='x'); self.start=ttk.Button(bottom,text='Run selected workflow',command=self.launch); self.start.pack(side='left'); self.stop=ttk.Button(bottom,text='Cancel process',command=self.cancel,state='disabled'); self.stop.pack(side='left',padx=8); self.progress=ttk.Progressbar(bottom,mode='indeterminate'); self.progress.pack(side='left',fill='x',expand=True,padx=8); self.status=ttk.Label(bottom,text='Ready'); self.status.pack(side='right')
        self.log=tk.Text(self,height=10,wrap='word',state='disabled'); self.log.pack(fill='both',padx=10,pady=(0,10)); self.populate(json.loads(self.cfg_path.read_text(encoding='utf-8'))); self.after(100,self.poll)
    def tab(self,name):
        f=ttk.Frame(self.tabs,padding=12); self.tabs.add(f,text=name); return f
    def editor(self,parent):
        t=tk.Text(parent,wrap='none',undo=True); t.pack(fill='both',expand=True); return t
    def field(self,parent,key,label,default='',browse=None,choices=None):
        row=ttk.Frame(parent); row.pack(fill='x',pady=3); v=tk.BooleanVar(value=default) if isinstance(default,bool) else tk.StringVar(value=default); self.vars[key]=v
        if isinstance(default,bool): ttk.Checkbutton(row,text=label,variable=v).pack(anchor='w'); return
        ttk.Label(row,text=label,width=48).pack(side='left'); w=ttk.Combobox(row,textvariable=v,values=choices,state='readonly') if choices else ttk.Entry(row,textvariable=v); w.pack(side='left',fill='x',expand=True)
        if browse: ttk.Button(row,text='Browse…',command=lambda:self.browse(v,browse)).pack(side='left',padx=4)
    def browse(self,v,kind):
        p={'open':filedialog.askopenfilename,'save':filedialog.asksaveasfilename,'dir':filedialog.askdirectory}[kind]();
        if p:v.set(p)
    def put(self,w,data): w.delete('1.0','end'); w.insert('1.0',json.dumps(data,indent=2,ensure_ascii=False))
    def setcols(self,cols): self.list.delete(0,'end'); [self.list.insert('end',c) for c in cols]
    def move(self,d):
        s=self.list.curselection()
        if not s:return
        i=s[0]; j=max(0,min(self.list.size()-1,i+d)); x=self.list.get(i); self.list.delete(i); self.list.insert(j,x); self.list.selection_set(j); self.list.see(j)
    def populate(self,c):
        self.config=c; self.pathlabel.config(text=str(self.cfg_path)); self.put(self.cattext,c.get('categories',{})); self.put(self.hartext,c.get('harness',{})); self.put(self.raw,c)
        cols=c.get('column_order',[]); self.setcols(cols+[x for x in self.column_defaults if x not in cols])
        for key,v in self.vars.items():
            if key in ('mode','assembly','source','output','excel','preview','export','overwrite'):continue
            group,_,name=key.partition('.'); val=c.get({'desc':'descriptor_lookup'}.get(group,group),{}).get(name) if name else c.get(key)
            if key=='revision_parameters' and val is None:val=['PTC_WM_REVISION','REVISION','REV']
            if val is not None:v.set(', '.join(val) if isinstance(val,list) else val)
            elif not isinstance(v,tk.BooleanVar):v.set('')
    def collect(self):
        c=json.loads(self.raw.get('1.0','end')); c['categories']=json.loads(self.cattext.get('1.0','end')); c['harness']=json.loads(self.hartext.get('1.0','end')); c['column_order']=list(self.list.get(0,'end'))
        for key,v in self.vars.items():
            if key in ('mode','assembly','source','output','excel','preview','export','overwrite'):continue
            group,_,name=key.partition('.'); val=v.get(); target=c.setdefault({'desc':'descriptor_lookup'}.get(group,group),{}) if name else c; k=name or key
            if key in ('port','creo_version'):val=int(val)
            elif key=='high_mass_warning':val=float(val)
            elif k in ('descriptor_columns','high_value_substrings','revision_parameters'):val=[x.strip() for x in val.split(',') if x.strip()]
            elif k in ('report_unit','path','progid') and not val:val=None
            target[k]=val
        return c
    def load(self):
        p=filedialog.askopenfilename(filetypes=[('JSON','*.json')]);
        if p:
            try:c=json.loads(Path(p).read_text(encoding='utf-8')); self.cfg_path=Path(p); self.populate(c)
            except Exception as e:messagebox.showerror('Config error',str(e))
    def save(self):
        try:
            c=self.collect(); p=filedialog.asksaveasfilename(defaultextension='.json',filetypes=[('JSON','*.json')]);
            if p:Path(p).write_text(json.dumps(c,indent=2,ensure_ascii=False),encoding='utf-8'); self.cfg_path=Path(p); self.populate(c)
        except Exception as e:messagebox.showerror('Config error',str(e))
    def launch(self):
        try:
            c=self.collect(); v={k:x.get() for k,x in self.vars.items()}; mode=v['mode']; folder=self.cfg_path.resolve().parent
            if mode!='Mass report' and mode!='COM diagnostics' and not Path(v['source']).is_file():raise ValueError('Select a valid report file.')
            if mode=='Harness' and v['excel'] and not messagebox.askyesno('Update workbook','Harness analysis will update the selected workbook. Continue?'):return
            if mode=='Harness':
                c=c['harness']; c['creo_host']=v['host']; c['creo_port']=int(v['port'])
            f=tempfile.NamedTemporaryFile(mode='w',encoding='utf-8',suffix='.json',prefix='gui_run_',dir=folder,delete=False); json.dump(c,f,ensure_ascii=False); f.close()
            args=command(mode,f.name,**{k:v[k] for k in ('source','assembly','output','export','overwrite','preview','excel')}); self.running=True; self.start.config(state='disabled'); self.stop.config(state='normal'); self.progress.start(); self.status.config(text='Running'); self.append('\n'+subprocess.list2cmdline(args)+'\n'); threading.Thread(target=self.worker,args=(args,folder,f.name),daemon=True).start()
        except Exception as e:messagebox.showerror('Cannot run',str(e))
    def worker(self,args,folder,tmp):
        code=-1
        try:
            self.proc=subprocess.Popen(args,cwd=folder,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace',env={**os.environ,'PYTHONIOENCODING':'utf-8'}); 
            for line in self.proc.stdout:self.events.put(('log',line))
            code=self.proc.wait()
        except Exception as e:self.events.put(('log',str(e)+'\n'))
        finally:
            self.proc=None; Path(tmp).unlink(missing_ok=True); self.events.put(('done',code))
    def cancel(self):
        if self.proc and messagebox.askyesno('Cancel','Stop the Python process? Partial outputs or open Creo/Visio sessions may remain.'):self.proc.terminate()
    def append(self,s):self.log.config(state='normal'); self.log.insert('end',s); self.log.see('end'); self.log.config(state='disabled')
    def poll(self):
        while not self.events.empty():
            kind,val=self.events.get()
            if kind=='log':self.append(val)
            else:self.running=False; self.progress.stop(); self.start.config(state='normal'); self.stop.config(state='disabled'); self.status.config(text=f'Exit code: {val}'); self.append(f'\nProcess finished: {val}\n')
        self.after(100,self.poll)

if __name__=='__main__': GUI().mainloop()
