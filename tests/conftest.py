import os
os.environ['TRANSLATION_PROVIDER']='off'
os.environ['ONLINE_NAME_LOOKUP']='0'
os.environ['DOWNLOAD_IMAGES']='0'

# 某些 Windows 测试宿主不继承这两个系统路径。
if os.name == 'nt':
    os.environ.setdefault('SystemRoot', 'C:\\Windows')
    os.environ.setdefault('WINDIR', 'C:\\Windows')
