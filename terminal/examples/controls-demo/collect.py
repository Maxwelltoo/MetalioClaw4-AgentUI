import os

if os.environ['METALIO_APP_PROFILE'] not in ('quiet', 'normal'):
    raise SystemExit(1)
print('{"count":2}')
