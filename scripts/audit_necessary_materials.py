from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import time

from mm_assist.config import ROOT
from mm_assist.life_plan.acquisition import acquisition_plan, material_source_references
from mm_assist.life_plan.elixir_reserve import RESERVE_GOALS, observed_recipes
from mm_assist.life_plan.planner import _virtual_have, cycle_desired, necessary_desired
from mm_assist.life_plan.recipes import FILL_FROM, GATHER_NODE, material_recipes


def dependency_graph():
    recipes={name:{'kind':'processing','output_n':row.output_n,'inputs':dict(row.inputs),
                   'facility':row.facility} for name,row in material_recipes().items()}
    for name,row in observed_recipes().items():
        if row['kind']=='CraftingRecipe':
            recipes[name]={'kind':'crafting','output_n':row['output_n'],
                           'inputs':{i['name']:i['amount'] for i in row['ingredients']}}
    roots={**cycle_desired({}),**RESERVE_GOALS}
    nodes={};active=set()
    def visit(name):
        if name in active:raise ValueError('recipe cycle: '+name)
        if name in nodes:return
        active.add(name)
        row=recipes.get(name)
        if row is not None:
            nodes[name]=row
            for child in row['inputs']:visit(child)
        else:
            nodes[name]={'kind':'gather','skill':GATHER_NODE[name][0],
                         'detail':GATHER_NODE[name][1]} if name in GATHER_NODE else {
                'kind':'manual','source':material_source_references().get(name,{'kind':'unknown'})}
            if name in FILL_FROM:
                source,qty=FILL_FROM[name]
                nodes[name]['inputs']={source:qty}
                visit(source)
        active.remove(name)
    for name in roots:visit(name)
    return {'roots':roots,'nodes':nodes}


def audit_snapshot(snapshot):
    graph=dependency_graph()
    projected=_virtual_have(snapshot)
    desired=necessary_desired(projected)
    catalogs={};producers={}
    for filename in ['altering_process_catalog.json','craft_recipes.json']:
        path=ROOT/'knowledge/items'/filename
        content=path.read_bytes();catalogs[filename]=hashlib.sha256(content).hexdigest()
        rows=json.loads(content)['recipes']
        for row in rows:
            results=([{'name':row['result_name']}] if 'result_name' in row else row.get('consumable_results',[]))
            for result in results:
                producers.setdefault(result['name'],[]).append({'catalog':filename,
                    'sheet_id':row.get('sheet_id'),'recipe':row.get('display_name',row.get('result_name')),
                    'variant':row.get('variant_hint'),'status':row.get('tw_status')})
    terminals={name:{**row,'catalog_producers':producers.get(name,[])} for name,row in graph['nodes'].items()
               if row['kind'] not in {'processing','crafting'}}
    unresolved_processing={name:row['catalog_producers'] for name,row in terminals.items() if row['catalog_producers']}
    return {'at':time.time(),'snapshot':asdict(snapshot),'projected_items':projected,'desired':desired,
            'routes':acquisition_plan(projected,desired),'graph':graph,'terminals':terminals,
            'unexpanded_catalog_producers':unresolved_processing,'catalog_sha256':catalogs,
            'source_reference_limit':'External shop/drop/barter references are hints, not current game verification or automatic purchase authority.',
            'queue_limit':'Projected items include queued outputs; snapshot.items alone is current bag stock.'}


def main():
    parser=argparse.ArgumentParser(description='只读核对全部必要物品的加工与製作材料链')
    parser.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    from mm_assist.life_plan.snapshot import take_snapshot
    from mm_assist.memory.process import close_handle,kernel32,process_birth,process_handle_alive
    ready=json.loads((ROOT/'logs/state_watch_ready.json').read_text('utf8'))
    h=kernel32.OpenProcess(0x1000,False,ready['pid'])
    try:
        assert h and process_handle_alive(h) and time.time()-ready['updated_at_unix']<3
        watch={'pid':ready['pid'],'birth':process_birth(h)}
        snapshot=take_snapshot(include_tools=False,include_skills=False,budget_s=3)
        assert snapshot.ok
        report=audit_snapshot(snapshot)
        assert process_handle_alive(h) and process_birth(h)==watch['birth']
    finally:
        if h:close_handle(h)
    report['watch']=watch
    report['source_sha256']={str(n.relative_to(ROOT)):hashlib.sha256(n.read_bytes()).hexdigest()
                            for n in (ROOT/'src').rglob('*.py')}
    report['source_reference_sha256']=hashlib.sha256((ROOT/'knowledge/items/material_source_references.json').read_bytes()).hexdigest()
    assert not args.output.exists()
    args.output.write_text(json.dumps(report,ensure_ascii=False),encoding='utf8')
    print(json.dumps({'output':str(args.output),'roots':len(report['graph']['roots']),
        'nodes':len(report['graph']['nodes']),'terminals':len(report['terminals']),
        'unexpanded_catalog_producers':report['unexpanded_catalog_producers'],
        'missing':{key:[{'name':row['name'],'missing':row['missing']} for row in report['routes'][key]]
                   for key in ['gather','processing','manual_materials']}},ensure_ascii=False))


if __name__=='__main__':main()
