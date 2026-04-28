#!/usr/bin/env python3
import os
import sys
import time
import shutil
import subprocess
import threading
import re


TEST_DIR = "auto_test_dir"
LOG_FILE = "monitor_output.log"
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


class CaptureOutput:
    def __init__(self):
        self.lines = []
        self.lock = threading.Lock()
        self.running = False
    
    def start(self):
        self.running = True
    
    def stop(self):
        self.running = False
    
    def add_line(self, line):
        with self.lock:
            self.lines.append(line.rstrip('\n'))
    
    def get_lines(self):
        with self.lock:
            return list(self.lines)
    
    def clear(self):
        with self.lock:
            self.lines = []


def clean_test_dir():
    if os.path.exists(TEST_DIR):
        shutil.rmtree(TEST_DIR)
    os.makedirs(TEST_DIR)
    os.makedirs(os.path.join(TEST_DIR, "subdir"))
    os.makedirs(os.path.join(TEST_DIR, "exclude_me"))


def parse_monitor_events(lines):
    events = []
    current_event = None
    
    for line in lines:
        match = re.search(r'\]\s*(CREATED|MODIFIED|DELETED|MOVED):\s*(.+)', line)
        if match:
            if current_event:
                events.append(current_event)
            event_type = match.group(1).lower()
            filepath = match.group(2).strip()
            
            if ' (source:' in filepath:
                filepath = filepath.split(' (source:')[0].strip()
            
            current_event = {
                'type': event_type,
                'filepath': filepath,
                'old_hash': None,
                'new_hash': None
            }
            continue
        
        if current_event:
            hash_match = re.search(r'Old hash:\s*(\w+)', line)
            if hash_match:
                current_event['old_hash'] = hash_match.group(1)
                continue
            
            hash_match = re.search(r'New hash:\s*(\w+)', line)
            if hash_match:
                current_event['new_hash'] = hash_match.group(1)
                continue
    
    if current_event:
        events.append(current_event)
    
    return events


def find_event(events, event_type, filename_part=None):
    for event in events:
        if event['type'] == event_type:
            if filename_part is None or filename_part in event['filepath']:
                return event
    return None


def run_test():
    print("=" * 70)
    print("文件监控工具自动化测试")
    print("=" * 70)
    
    clean_test_dir()
    
    with open(os.path.join(TEST_DIR, "initial.txt"), 'w') as f:
        f.write("Initial content")
    
    print(f"\n[准备] 测试目录: {os.path.abspath(TEST_DIR)}")
    print(f"[准备] 日志文件: {os.path.abspath(LOG_FILE)}")
    
    if os.path.exists(LOG_FILE):
        os.remove(LOG_FILE)
    
    monitor_cmd = [
        sys.executable,
        os.path.join(SCRIPT_DIR, "monitor.py"),
        "--dir", TEST_DIR,
        "--exclude", "*.log",
        "--exclude", "exclude_me/*",
        "--exclude-mode", "path",
        "--algorithm", "sha256",
        "--log-file", LOG_FILE,
        "--alert-script", os.path.join(SCRIPT_DIR, "alert.sh")
    ]
    
    print(f"\n[启动] 启动监控工具...")
    print(f"    命令: {' '.join(monitor_cmd)}")
    
    capture = CaptureOutput()
    capture.start()
    
    def read_output(proc):
        while capture.running:
            try:
                line = proc.stdout.readline()
                if line:
                    capture.add_line(line)
                    print(line, end='', flush=True)
            except:
                break
    
    monitor_proc = subprocess.Popen(
        monitor_cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        cwd=SCRIPT_DIR
    )
    
    output_thread = threading.Thread(target=read_output, args=(monitor_proc,), daemon=True)
    output_thread.start()
    
    time.sleep(2)
    print("\n[等待] 监控工具就绪...")
    time.sleep(1)
    
    test_results = []
    
    def wait_for_events(expected_count, timeout=5):
        start = time.time()
        while time.time() - start < timeout:
            events = parse_monitor_events(capture.get_lines())
            if len(events) >= expected_count:
                time.sleep(0.5)
                return parse_monitor_events(capture.get_lines())
            time.sleep(0.2)
        return parse_monitor_events(capture.get_lines())
    
    print("\n" + "-" * 70)
    print("[测试 1/6] 创建文件事件")
    print("-" * 70)
    
    test_file1 = os.path.join(TEST_DIR, "file1.txt")
    with open(test_file1, 'w') as f:
        f.write("Hello World v1")
    print(f"    操作: 创建 {test_file1}")
    
    events = wait_for_events(1)
    create_event = find_event(events, 'created', 'file1.txt')
    
    if create_event:
        print(f"    [通过] 捕获到 CREATED 事件")
        print(f"        文件路径: {create_event['filepath']}")
        print(f"        新哈希: {create_event['new_hash']}")
        test_results.append(("创建文件事件", True))
    else:
        print(f"    [失败] 未捕获到 CREATED 事件")
        test_results.append(("创建文件事件", False))
    
    print("\n" + "-" * 70)
    print("[测试 2/6] 修改文件事件")
    print("-" * 70)
    
    with open(test_file1, 'w') as f:
        f.write("Hello World v2 - Modified!")
    print(f"    操作: 修改 {test_file1}")
    
    events = wait_for_events(len(events) + 1)
    modify_event = find_event(events, 'modified', 'file1.txt')
    
    if modify_event and modify_event['old_hash'] and modify_event['new_hash']:
        print(f"    [通过] 捕获到 MODIFIED 事件")
        print(f"        文件路径: {modify_event['filepath']}")
        print(f"        旧哈希: {modify_event['old_hash']}")
        print(f"        新哈希: {modify_event['new_hash']}")
        if modify_event['old_hash'] != modify_event['new_hash']:
            print(f"        [验证] 哈希值不同 ✓")
            test_results.append(("修改文件事件", True))
        else:
            print(f"        [警告] 哈希值相同")
            test_results.append(("修改文件事件", False))
    else:
        print(f"    [失败] 未捕获到 MODIFIED 事件或哈希不完整")
        test_results.append(("修改文件事件", False))
    
    print("\n" + "-" * 70)
    print("[测试 3/6] 排除模式测试 (创建 *.log 文件)")
    print("-" * 70)
    
    log_file = os.path.join(TEST_DIR, "test.log")
    with open(log_file, 'w') as f:
        f.write("This is a log file")
    print(f"    操作: 创建 {log_file} (应该被排除)")
    
    events_before = len(parse_monitor_events(capture.get_lines()))
    time.sleep(2)
    events_after = parse_monitor_events(capture.get_lines())
    
    log_created = find_event(events_after, 'created', 'test.log')
    
    if not log_created:
        print(f"    [通过] *.log 文件被正确排除，未产生事件")
        test_results.append(("排除模式测试", True))
    else:
        print(f"    [失败] *.log 文件不应被监控到")
        test_results.append(("排除模式测试", False))
    
    print("\n" + "-" * 70)
    print("[测试 4/6] 移动/重命名文件事件")
    print("-" * 70)
    
    test_file1_renamed = os.path.join(TEST_DIR, "file1_renamed.txt")
    os.rename(test_file1, test_file1_renamed)
    print(f"    操作: 移动 {test_file1} -> {test_file1_renamed}")
    
    events = wait_for_events(len(events_after) + 1)
    move_event = find_event(events, 'moved', 'file1_renamed.txt')
    
    if move_event:
        print(f"    [通过] 捕获到 MOVED 事件")
        print(f"        文件路径: {move_event['filepath']}")
        if move_event['old_hash']:
            print(f"        旧哈希: {move_event['old_hash']}")
        if move_event['new_hash']:
            print(f"        新哈希: {move_event['new_hash']}")
        test_results.append(("移动文件事件", True))
    else:
        print(f"    [失败] 未捕获到 MOVED 事件")
        test_results.append(("移动文件事件", False))
    
    print("\n" + "-" * 70)
    print("[测试 5/6] 删除文件事件")
    print("-" * 70)
    
    os.remove(test_file1_renamed)
    print(f"    操作: 删除 {test_file1_renamed}")
    
    events = wait_for_events(len(events) + 1)
    delete_event = find_event(events, 'deleted', 'file1_renamed.txt')
    
    if delete_event:
        print(f"    [通过] 捕获到 DELETED 事件")
        print(f"        文件路径: {delete_event['filepath']}")
        if delete_event['old_hash']:
            print(f"        旧哈希: {delete_event['old_hash']}")
        test_results.append(("删除文件事件", True))
    else:
        print(f"    [失败] 未捕获到 DELETED 事件")
        test_results.append(("删除文件事件", False))
    
    print("\n" + "-" * 70)
    print("[测试 6/6] 子目录文件事件")
    print("-" * 70)
    
    subdir_file = os.path.join(TEST_DIR, "subdir", "file_in_subdir.txt")
    with open(subdir_file, 'w') as f:
        f.write("Content in subdirectory")
    print(f"    操作: 创建 {subdir_file}")
    
    events = wait_for_events(len(events) + 1)
    create_event = find_event(events, 'created', 'file_in_subdir.txt')
    
    if create_event:
        print(f"    [通过] 捕获到子目录 CREATED 事件")
        print(f"        文件路径: {create_event['filepath']}")
        print(f"        新哈希: {create_event['new_hash']}")
        test_results.append(("子目录文件事件", True))
    else:
        print(f"    [失败] 未捕获到子目录 CREATED 事件")
        test_results.append(("子目录文件事件", False))
    
    print("\n" + "=" * 70)
    print("测试结果汇总")
    print("=" * 70)
    
    passed = sum(1 for _, result in test_results if result)
    total = len(test_results)
    
    for test_name, result in test_results:
        status = "通过" if result else "失败"
        status_mark = "✓" if result else "✗"
        print(f"  {status_mark} {test_name}: {status}")
    
    print(f"\n总计: {passed}/{total} 测试通过")
    
    print("\n" + "=" * 70)
    print("监控工具实际捕获的事件日志")
    print("=" * 70)
    
    all_events = parse_monitor_events(capture.get_lines())
    for i, event in enumerate(all_events, 1):
        print(f"\n事件 {i}: {event['type'].upper()}")
        print(f"  文件路径: {event['filepath']}")
        if event['old_hash']:
            print(f"  旧哈希: {event['old_hash']}")
        if event['new_hash']:
            print(f"  新哈希: {event['new_hash']}")
    
    if os.path.exists(LOG_FILE):
        print(f"\n[日志] 完整日志已保存到: {os.path.abspath(LOG_FILE)}")
    
    print("\n[清理] 停止监控工具...")
    capture.stop()
    monitor_proc.terminate()
    try:
        monitor_proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        monitor_proc.kill()
    
    print("\n[完成] 测试结束")
    
    return passed == total


if __name__ == "__main__":
    success = run_test()
    sys.exit(0 if success else 1)
