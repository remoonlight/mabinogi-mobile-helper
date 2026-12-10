def stop_fact(*identities):
    captions={'runtime':('遊戲已執行過久。','請重新啟動遊戲。'),
              'disconnect':('與遊戲伺服器的連線已中斷。','請稍後再重新連線。(ERROR 83)')}
    return {'windows':[],'popups':[{'title':captions[key][0],'message':captions[key][1]}
                                  for key in identities]}


def install_stops(monkeypatch,module,observe=lambda:('runtime','disconnect')):
    monkeypatch.setattr(module,'_native_stop_fact',lambda:stop_fact(*observe()))
