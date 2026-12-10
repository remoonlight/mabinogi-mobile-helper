import copy
import time

from mm_assist.memory.readers import ui_stack


def install_repair_control(monkeypatch,profile):
    kinds={'repair_skip':'SkipButtonUIInstance','repair_confirm':'EquipmentRepairListUIInstance'}
    labels={'repair_skip':'跳過對話','repair_confirm':'修理'}
    identity={'pid':77,'birth':'synthetic-repair-controls'}
    native={'profile':profile,'present':True,'src':'unity_prefab','game_pid':77,
            'process_identity':identity,'screen_size':[1920,1440],
            'identity':[0x10000+i*0x10000 for i in range(7)],
            'buttons':{labels[profile]:{'present':True,'usable':True,'rect':[1000,600,100,40]}}}
    class Reader:
        def read(self,**kwargs):
            return ui_stack.UiStackSnap(names=[kinds[profile]],ready=True,sampled_ts=time.time(),process_identity=identity)
        def read_repair_ui(self,*args,**kwargs):return copy.deepcopy(native)
        read_repair_all_ui=read_repair_ui
    monkeypatch.setattr(ui_stack,'shared_ui_stack_reader',Reader)
    monkeypatch.setattr('mm_assist.memory.process.pid_from_hwnd',lambda hwnd:77)
    return native
