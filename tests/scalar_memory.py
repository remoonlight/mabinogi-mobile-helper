from mm_assist.memory import process


def install_scalar_memory(monkeypatch,module,ptrs,values,*,byte_addresses=()):
    def read(handle,address,size):
        if size==4096:return None
        data={}
        for table,width,reader in [(ptrs,8,module.read_ptr),(values,4,module.read_u32)]:
            for start in table:
                length=1 if table is values and start in byte_addresses else width
                if address>=start+length or address+size<=start:continue
                value=(module.read_u8 if length==1 else reader)(handle,start)
                if value is None:continue
                raw=int(value).to_bytes(length,'little',signed=False)
                data.update({start+i:v for i,v in enumerate(raw)})
        try:return bytes(data[address+i] for i in range(size))
        except KeyError:return None
    monkeypatch.setattr(process,'read_mem',read)
    return read
