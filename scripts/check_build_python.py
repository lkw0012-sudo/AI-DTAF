import struct,sys
if sys.version_info[:3] != (3,12,14) or struct.calcsize('P') != 8 or sys.platform != 'win32':
    raise SystemExit('Use Windows CPython 3.12.14 x64 for this locked release build.')
