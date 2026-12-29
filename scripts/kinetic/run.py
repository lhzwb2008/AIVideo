"""Render an alternate cut from an existing explainer. Never publish or replace the original."""
from __future__ import annotations
import argparse
from pathlib import Path
import director
from ingest import load_source, source_page

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('source',type=Path,nargs='?',help='explainer directory or explainer_page.html, defaults to latest completed job')
    cli.add_argument('--root',type=Path,default=director.ROOT,help='Project directory for original logs and configuration')
    cli.add_argument('--out',type=Path,help='Dedicated folder for this experiment')
    cli.add_argument('--fps',type=int,choices=(15,24,25,30),default=30)
    cli.add_argument('--workers',type=int,choices=range(1,6),default=3,help='Concurrent Kiro requests')
    cli.add_argument('--offline',action='store_true',help='Use matching cached model responses only')
    cli.add_argument('--compare',action='store_true',help='Also export an original / dynamic comparison')
    mode=cli.add_mutually_exclusive_group()
    mode.add_argument('--plan',action='store_true',help='Only create the storyboard')
    mode.add_argument('--preview',action='store_true',help='Storyboard and JPG contact sheet only')
    args=cli.parse_args()
    root=args.root.resolve()
    director.ROOT=root
    page=source_page(args.source,root)
    data,media=load_source(page,root=root)
    out=(args.out or root/'logs'/'zh'/'kinetic'/director.fingerprint(data)).resolve()
    if out==media.resolve().parent:
        cli.error('Use a separate output directory.')
    out.mkdir(parents=True,exist_ok=True)
    print(f'[source] {media} | {data["title"]} | {data["total"]}s | {len(data["cues"])} cues',flush=True)
    print(f'[out] {out}',flush=True)
    board=director.design(data,out,offline=args.offline,workers=args.workers)
    models={board['model']}|{s['model'] for s in board['shots']}
    print('[plan]',len(board['shots']),'shots,',sum(len(q['layers']) for q in board['shots']),'layers',sorted(models),flush=True)
    if args.plan:return
    from film import render
    badge=page.parent/'badge.png'
    target=render(out/'board.json',media,out/'dynamic.mp4',preview_only=args.preview,fps=args.fps,
                  cover=page.parent.parent/'cover.png',badge=badge if badge.is_file() else None)
    print('[result]',target,flush=True)
    if args.preview:return
    from compare import compare,same_audio
    info=dict(source=media.name,duration=data['total'],fps=args.fps,shots=len(board['shots']),
              models=sorted(models),audio_copy=media.suffix.lower()=='.mp4' and same_audio(media,target),sourceHash=board['sourceHash'])
    print('[audio] identical packets:',info['audio_copy'],flush=True)
    if args.compare:
        if media.suffix.lower()!='.mp4':raise ValueError('Comparison requires the original MP4')
        side=compare(media,target,out/'compare.mp4')
        info['comparison_audio_copy']=same_audio(media,side)
        print('[compare]',side,'original audio:',info['comparison_audio_copy'],flush=True)
    director.dump(out/'report.json',info)

if __name__=='__main__':
    main()
