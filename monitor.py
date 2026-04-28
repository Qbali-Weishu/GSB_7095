#!/usr/bin/env python3
import argparse
import hashlib
import subprocess
import os
import re
import time
import json
import fnmatch
from datetime import datetime
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileSystemEvent


class FileMonitorHandler(FileSystemEventHandler):
    def __init__(self, monitor_dir, exclude_patterns, hash_algorithm, alert_script):
        self.monitor_dir = os.path.abspath(monitor_dir)
        self.exclude_patterns = exclude_patterns
        self.hash_algorithm = hash_algorithm
        self.alert_script = alert_script
        self.file_hashes = {}
        self.event_buffer = {}
        self._init_file_hashes()

    def _init_file_hashes(self):
        for root, dirs, files in os.walk(self.monitor_dir):
            dirs[:] = [d for d in dirs if not self._should_exclude(os.path.join(root, d))]
            for filename in files:
                filepath = os.path.join(root, filename)
                if not self._should_exclude(filepath):
                    self.file_hashes[filepath] = self._calculate_hash(filepath)

    def _should_exclude(self, filepath):
        if not self.exclude_patterns:
            return False
        rel_path = os.path.relpath(filepath, self.monitor_dir)
        for pattern in self.exclude_patterns:
            if fnmatch.fnmatch(rel_path, pattern) or fnmatch.fnmatch(os.path.basename(filepath), pattern):
                return True
        return False

    def _calculate_hash(self, filepath):
        try:
            hash_obj = hashlib.new(self.hash_algorithm)
            with open(filepath, 'rb') as f:
                while chunk := f.read(8192):
                    hash_obj.update(chunk)
            return hash_obj.hexdigest()
        except (PermissionError, IsADirectoryError, FileNotFoundError):
            return None

    def _trigger_alert(self, event_type, filepath, old_hash=None, new_hash=None):
        timestamp = datetime.now().isoformat()
        alert_data = {
            "timestamp": timestamp,
            "event_type": event_type,
            "filepath": filepath,
            "old_hash": old_hash,
            "new_hash": new_hash,
            "hash_algorithm": self.hash_algorithm
        }
        
        print(f"[{timestamp}] {event_type.upper()}: {filepath}")
        if old_hash or new_hash:
            if old_hash:
                print(f"  Old hash: {old_hash}")
            if new_hash:
                print(f"  New hash: {new_hash}")
        
        if self.alert_script and os.path.exists(self.alert_script):
            try:
                env = os.environ.copy()
                env.update({
                    "MONITOR_EVENT_TYPE": event_type,
                    "MONITOR_FILEPATH": filepath,
                    "MONITOR_OLD_HASH": old_hash or "",
                    "MONITOR_NEW_HASH": new_hash or "",
                    "MONITOR_TIMESTAMP": timestamp,
                    "MONITOR_HASH_ALGORITHM": self.hash_algorithm
                })
                
                result = subprocess.run(
                    [self.alert_script, json.dumps(alert_data)],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                
                if result.stdout:
                    print(f"  Alert script output: {result.stdout.strip()}")
                if result.stderr:
                    print(f"  Alert script error: {result.stderr.strip()}")
                    
            except subprocess.TimeoutExpired:
                print(f"  Alert script timed out")
            except Exception as e:
                print(f"  Failed to execute alert script: {e}")

    def on_created(self, event: FileSystemEvent):
        if event.is_directory:
            return
        filepath = os.path.abspath(event.src_path)
        if self._should_exclude(filepath):
            return
        
        new_hash = self._calculate_hash(filepath)
        self.file_hashes[filepath] = new_hash
        self._trigger_alert("created", filepath, new_hash=new_hash)

    def on_modified(self, event: FileSystemEvent):
        if event.is_directory:
            return
        filepath = os.path.abspath(event.src_path)
        if self._should_exclude(filepath):
            return
        
        old_hash = self.file_hashes.get(filepath)
        new_hash = self._calculate_hash(filepath)
        
        if old_hash != new_hash:
            self.file_hashes[filepath] = new_hash
            self._trigger_alert("modified", filepath, old_hash=old_hash, new_hash=new_hash)

    def on_deleted(self, event: FileSystemEvent):
        if event.is_directory:
            return
        filepath = os.path.abspath(event.src_path)
        if self._should_exclude(filepath):
            return
        
        old_hash = self.file_hashes.pop(filepath, None)
        self._trigger_alert("deleted", filepath, old_hash=old_hash)

    def on_moved(self, event: FileSystemEvent):
        if event.is_directory:
            return
        src_path = os.path.abspath(event.src_path)
        dest_path = os.path.abspath(event.dest_path)
        
        if self._should_exclude(src_path) and self._should_exclude(dest_path):
            return
        
        old_hash = self.file_hashes.pop(src_path, None)
        new_hash = self._calculate_hash(dest_path)
        self.file_hashes[dest_path] = new_hash
        
        self._trigger_alert("moved", dest_path, old_hash=old_hash, new_hash=new_hash)
        print(f"  Source: {src_path}")


def main():
    parser = argparse.ArgumentParser(description='实时监控目录文件变更并记录哈希变化')
    parser.add_argument('--dir', '-d', required=True, help='监控目录路径')
    parser.add_argument('--exclude', '-e', action='append', default=[], 
                        help='排除模式（可多次使用），如：*.log、.DS_Store')
    parser.add_argument('--algorithm', '-a', default='sha256',
                        choices=['md5', 'sha1', 'sha224', 'sha256', 'sha384', 'sha512'],
                        help='哈希算法（默认：sha256）')
    parser.add_argument('--alert-script', '-s', default=None,
                        help='告警脚本路径，将在事件发生时被调用')
    
    args = parser.parse_args()
    
    monitor_dir = args.dir
    if not os.path.exists(monitor_dir):
        print(f"错误：监控目录不存在: {monitor_dir}")
        exit(1)
    if not os.path.isdir(monitor_dir):
        print(f"错误：路径不是目录: {monitor_dir}")
        exit(1)
    
    print(f"=" * 60)
    print(f"文件监控工具已启动")
    print(f"=" * 60)
    print(f"监控目录: {os.path.abspath(monitor_dir)}")
    print(f"排除模式: {args.exclude if args.exclude else '无'}")
    print(f"哈希算法: {args.algorithm}")
    print(f"告警脚本: {args.alert_script or '未配置'}")
    print(f"=" * 60)
    print(f"正在监听文件变更事件... (按 Ctrl+C 停止)")
    print()
    
    event_handler = FileMonitorHandler(
        monitor_dir=monitor_dir,
        exclude_patterns=args.exclude,
        hash_algorithm=args.algorithm,
        alert_script=args.alert_script
    )
    
    observer = Observer()
    observer.schedule(event_handler, monitor_dir, recursive=True)
    observer.start()
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n\n正在停止监控...")
        observer.stop()
    
    observer.join()
    print("监控已停止")


if __name__ == "__main__":
    main()
