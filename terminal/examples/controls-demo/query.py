import json
import os

# Only project synthetic presets. No configuration values leave the collector.
quiet = {'quiet': True, 'normal': False}[os.environ['METALIO_APP_PROFILE']]
rows = [dict(name='清晨播客', mode=2, level=16 if quiet else 28),
        dict(name='周末电影', mode=3, level=42 if quiet else 67)]
print(json.dumps(dict(presets=rows), ensure_ascii=False, separators=(',', ':')))
