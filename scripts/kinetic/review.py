"""Show representative frames from an existing contact sheet, then close automatically."""
from __future__ import annotations
import argparse
from pathlib import Path
from PIL import Image

def review(sheet, seconds):
    import tkinter as tk
    from PIL import ImageTk
    root=tk.Tk()
    root.title('Kinetic  /  Finance  •  keyframe review')
    root.configure(bg='#101923')
    root.bind('<Escape>',lambda _:root.destroy())
    with Image.open(sheet) as img:
        columns=(img.width-6)//303
        rows=(img.height-6)//558
        if columns not in (2,4,6) or not rows:raise ValueError('Expected film.py contact sheet')
        hero=[]
        for i in range(1,columns*rows,2):
            x,y=6+303*(i%columns),6+558*(i//columns)
            tile=img.crop((x,y,x+297,y+552))
            if tile.convert('L').getextrema()[1]>166:hero.append(tile)
    if not hero:raise ValueError('No visible shots')
    width,height=root.winfo_screenwidth()-100,root.winfo_screenheight()-155
    candidates=[(min(width/(n*303),height/(((len(hero)+n-1)//n)*558)),n) for n in range(1,11)]
    scale,n=max(candidates)
    scale=min(1,scale)
    w,h=int(303*scale),int(558*scale)
    panel=Image.new('RGB',(w*n,h*((len(hero)+n-1)//n)),'#101923')
    for i,tile in enumerate(hero):
        panel.paste(tile.resize((w-4,h-4),Image.Resampling.LANCZOS),(i%n*w,i//n*h))
    photo=ImageTk.PhotoImage(panel)
    tk.Label(root,image=photo,borderwidth=0).pack()
    root.geometry(f'+{(width+100-panel.width)//2}+57')
    root.after(seconds*1000,root.destroy)
    root.mainloop()

if __name__=='__main__':
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument('sheet',type=Path)
    arg.add_argument('--seconds',type=int,default=22)
    options=arg.parse_args()
    review(options.sheet,options.seconds)
