import copy
import json
import time
from pathlib import Path
from types import SimpleNamespace as NS

FOLDER=Path(__file__).parent/'fixtures/living_skill'


def rect(frame,point):
    x,y=point;h,w=frame.shape[:2]
    assert 2<=x<=w-2 and 2<=y<=h-2
    rw,rh=min(160,2*x,2*(w-x)),min(48,2*y,2*(h-y))
    return [x-rw/2,y-rh/2,rw,rh]


def listing(frame,sid,name,*,point=(1280,760),visible=True):
    native=copy.deepcopy(json.loads((FOLDER/(sid+'.json')).read_text('utf8'))['fact'])
    native['screen_size']=[frame.shape[1],frame.shape[0]]
    native['viewport']=[0,0,frame.shape[1],frame.shape[0]]
    native['buttons']={label:button for label,button in native['buttons'].items()
        if button['rect'][0]+button['rect'][2]<=frame.shape[1] and button['rect'][1]+button['rect'][3]<=frame.shape[0]}
    if name not in native['models']:native['models'].append(name)
    if visible:
        native['buttons'][name]={'present':True,'usable':True,'rect':rect(frame,point)}
    else:native['buttons'].pop(name,None)
    return native


def detail(frame,sid,name,*,point=(770,790),usable=True):
    cards=json.loads((FOLDER/'native_cards_20261206.json').read_text('utf8'))
    native=copy.deepcopy(cards[sid]['fact'])
    native.update(item_name=name,screen_size=[frame.shape[1],frame.shape[0]])
    native['buttons']={'尋找附近位置':{**native['buttons']['尋找附近位置'],
        'present':True,'usable':usable,'rect':rect(frame,point)}}
    return native


def resolver(pages):
    declared={id(frame):(frame,native) for frame,native in pages}
    reads=[]
    def resolve(frame):
        pair=declared.get(id(frame));native=pair[1] if pair and pair[0] is frame else None
        node=('gather_detail:'+native.get('item_name','') if native['profile']=='skill_detail'
              else 'gather_skill:'+native['skill_id']) if native else 'unknown'
        reads.append(node)
        return NS(node=node,mmml_view=copy.deepcopy(native),stack_ready=True,stack_sampled_ts=time.time()+.001)
    resolve.reads=reads
    return resolve


def transition_io(sid,name,click,*,start_detail=False):
    changed=[start_detail]
    def send(*xy):
        result=click(*xy)
        if result:changed[0]=True
        return result
    def resolve(frame):
        native=detail(frame,sid,name,point=(30,40)) if changed[0] else listing(frame,sid,name,point=(10,20))
        return resolver([(frame,native)])(frame)
    return send,resolve
