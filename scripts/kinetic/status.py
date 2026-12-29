"""Read only non-secret Kinetic progress and the latest matching Douyin receipt."""
from __future__ import annotations
from pathlib import Path, PureWindowsPath
from datetime import datetime
from urllib.parse import urlsplit
import json
import re

ROOT = Path(__file__).resolve().parents[2]
ZH = ROOT / "logs" / "zh"

def read(path,default=None):
    try:
        return json.loads(path.read_text(encoding='utf-8-sig'))
    except (ValueError,OSError):
        return default or {}

def stamp(path):
    return datetime.fromtimestamp(path.stat().st_mtime).strftime('%m-%d %H:%M:%S')

def status():
    log = max((ROOT/'logs/scheduled').glob('*.log'),key=lambda p:p.stat().st_mtime,default=None)
    if log:
        print('scheduled',log.name,'updated',stamp(log))
        lines=log.read_text(encoding='utf-8-sig',errors='replace').splitlines()
        latest=[s for s in lines if re.search(r'^\[(kinetic|film|director|explainer|kiro)\]|Finished \(exit=|Archived this run:',s)]
        for line in latest[-6:]:
            print(line[:160])
    latest=max((ZH/'compose').glob('*/kinetic/board.json'),key=lambda p:p.stat().st_mtime,default=None)
    if latest:
        shots=read(latest).get('shots',[])
        print(stamp(latest),'board',latest.parent.parent.name,len(shots),'shots',sum(len(s['layers']) for s in shots),'layers',sorted(set(s['model'] for s in shots)))
    manifest=ZH/'video_manifest.jsonl'
    if not manifest.is_file():
        return
    for line in reversed(manifest.read_text(encoding='utf-8-sig').splitlines()):
        try:
            row=json.loads(line)
            if row.get('video'):break
        except ValueError:continue
    else:return
    name=PureWindowsPath(row['video']).name
    print('last MP4',name,row.get('renderer',row.get('compose')))
    receipt=read(ZH/'last_llm_douyin_publish.json')
    if PureWindowsPath(str(receipt.get('video',''))).name==name:
        url=urlsplit(receipt.get('url') or '')
        print('Douyin',receipt.get('ok'),receipt.get('published_at','pending'),url.hostname,url.path,
              'unverified' if 'submitted_unverified' in receipt.get('history',[]) else '')
        print('title',str(receipt.get('title',''))[:108])
    else:print('No matching Douyin receipt')
    summary=read(ZH/'make_publish_last.json')
    print('last summary UTC',summary.get('updated_at'),len(summary.get('failed',[])),'failed')
    for item in summary.get('made',[]):
        print('summary',PureWindowsPath(str(item.get('video',''))).name,'published',item.get('published'))

if __name__=='__main__':status()
