#!/usr/bin/env python3
"""Open the active Finder or terminal directory in the other application."""

import ctypes
import os
import subprocess
import sys


FINDER = 'com.apple.finder'
TERMINAL = 'com.apple.Terminal'
ITERM = 'com.googlecode.iterm2'

FINDER_DIRECTORY = '''
tell application "/System/Library/CoreServices/Finder.app"
    if (count of Finder windows) is 0 then error "请先打开一个访达窗口。"
    return POSIX path of (target of front Finder window as alias)
end tell
'''

TERMINAL_TTY = '''
if application "/System/Applications/Utilities/Terminal.app" is not running then error "请先打开一个 Terminal 窗口。"
tell application "/System/Applications/Utilities/Terminal.app"
    if (count of windows) is 0 then error "请先打开一个 Terminal 窗口。"
    return tty of selected tab of front window
end tell
'''

ITERM_TTY = '''
if application id "com.googlecode.iterm2" is not running then error "请先打开一个 iTerm 窗口。"
tell application id "com.googlecode.iterm2"
    if (count of windows) is 0 then error "请先打开一个 iTerm 窗口。"
    return tty of current session of current window
end tell
'''

ROUTES = {
    'ft': (FINDER_DIRECTORY, TERMINAL),
    'fi': (FINDER_DIRECTORY, ITERM),
    'tf': (TERMINAL_TTY, FINDER),
    'if': (ITERM_TTY, FINDER),
}

def run(*command):
    output = subprocess.run(command, capture_output=True, check=True, timeout=30).stdout
    return os.fsdecode(output.removesuffix(b'\n'))


def process_directory(pid):
    # The 64-bit Darwin ABI places pvi_cdir.vip_path at byte 152 of the
    # 2352-byte struct proc_vnodepathinfo. See <sys/proc_info.h>.
    path_offset, path_size = 152, 1024
    proc_pidinfo = ctypes.CDLL('/usr/lib/libproc.dylib').proc_pidinfo
    proc_pidinfo.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_uint64,
                            ctypes.c_void_p, ctypes.c_int)
    proc_pidinfo.restype = ctypes.c_int
    proc_pidvnodepathinfo = 9
    data = ctypes.create_string_buffer(2352)
    size = proc_pidinfo(pid, proc_pidvnodepathinfo, 0, data, len(data))
    if size != len(data):
        raise ValueError('无法读取终端前台进程的工作目录。')
    return os.fsdecode(data.raw[path_offset:path_offset + path_size].split(b'\0', 1)[0])


def terminal_directory(tty):
    if not tty.startswith('/dev/tty'):
        raise ValueError('当前终端窗口没有可用的本机会话。')
    processes = run('/bin/ps', '-t', os.path.basename(tty), '-o', 'pid=,pgid=,tpgid=')
    for line in processes.splitlines():
        pid, group, foreground = map(int, line.split())
        if pid == group == foreground:
            return process_directory(pid)
    raise ValueError('找不到当前终端会话的前台进程。')


def switch_directory(route):
    script, destination = ROUTES[route]
    path = run('/usr/bin/osascript', '-e', script)
    if destination == FINDER:
        path = terminal_directory(path)
    if not os.path.isabs(path) or not os.path.isdir(path):
        raise ValueError('当前目录不可用。请切换到一个真实的文件夹。')
    run('/usr/bin/open', '-b', destination, path)


def main():
    route, = sys.argv[1:]
    try:
        switch_directory(route)
    except subprocess.CalledProcessError as error:
        detail = os.fsdecode(error.stderr).strip()
        print(detail, file=sys.stderr)
        if '(-1743)' in detail:
            print('请在系统设置的「隐私与安全性 → 自动化」中允许 Alfred 控制来源应用。')
        elif route in ('fi', 'if') and ('com.googlecode.iterm2' in detail or 'LSCopyApplication' in detail):
            print('请确认已经安装 iTerm。')
        else:
            print(detail or '无法切换目录。请确认来源应用已打开。')
    except (OSError, ValueError) as error:
        print(error)
    except subprocess.TimeoutExpired:
        print('等待来源应用或系统超时，请重试。')


if __name__ == '__main__':
    main()
