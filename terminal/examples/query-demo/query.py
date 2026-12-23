import json

# Synthetic IDs only. Export a small summary and a separate detail projection.
devices, detail = [], []
for i in range(1, 49):
    uid = f'd{i:02d}'
    room = '书房' if i <= 24 else '客厅'
    name = f'{room}传感器 {i:02d}'
    devices.append(dict(id=uid, room=room, name=name, online=i % 6 != 0))
    detail.append(dict(id=uid, name=name, value=18 + i % 8, unit='摄氏度'))
print(json.dumps(dict(devices=devices, detail=detail), ensure_ascii=False, separators=(',', ':')))
