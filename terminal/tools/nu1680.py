"""Decode the NU1680 v1.4 register snapshot. Values are receiver-side only."""

def decode(line):
    ms, flags, status, chip, opt, lim, th, vset, io, pin, rect, ntc = map(int, line.split())
    def bits(value, names):
        return None if value<0 else [s for i,s in enumerate(names) if s and value & (1<<i)]
    def scaled(code, scale):
        return None if code<0 else round(code*scale, 2)
    faults = ['OCP','OVP2','OVP1','OTP','TEMP']
    data = dict(ms=ms, chip=None if chip<0 else f'0x{chip:04X}',
                events=bits(flags,['','startup','']+faults),
                status=bits(status,['LDO','RECT','']+faults))
    if chip==0x1680:
        data.update(option=None if opt<0 else hex(opt), limit=None if lim<0 else hex(lim),
                    temp_ept=None if opt<0 else bool(opt&2),
                    threshold_C=None if th<0 else (80,60,50,42)[th&3],
                    set_mV=scaled(vset,39.06), rect_mV=scaled(rect,9.766),
                    out_mA=scaled(io,1.953), temp_pin_mV=scaled(pin,9.766),
                    ntc_kohm=scaled(ntc,0.488))
    return data
