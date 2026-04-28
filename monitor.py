#!/usr/bin/env python3
import argparse
import hashlib
import subprocess
import os
import time
import json
import fnmatch
import threading
import queue
import sys
from datetime import datetime
from watchdog.observers import Observer
from watchdog.events import FileSystemEventHandler, FileSystemEvent


class AsyncFileMonitorHandler(FileSystemEventHandler):
    def __init__(self, monitor_dir, exclude_patterns, exclude_mode, hash_algorithm, 
                 alert_script, alert_retries, include_symlinks, log_file=None, log_interval=0):
        self.monitor_dir = os.path.abspath(monitor_dir)
        self.exclude_patterns = exclude_patterns
        self.exclude_mode = exclude_mode
        self.hash_algorithm = hash_algorithm
        self.alert_script = alert_script
        self.alert_retries = alert_retries
        self.include_symlinks = include_symlinks
        self.log_file = log_file
        self.log_interval = log_interval
        
        self.file_hashes = {}
        self.file_hashes_lock = threading.Lock()
        
        self.event_queue = queue.Queue()
        self.worker_thread = None
        self.running = False
        
        self._last_log_time = {}
        self._log_lock = threading.Lock()
        
        self._init_thread = None
        self._init_complete = threading.Event()
    
    def _normalize_path(self, filepath):
        return filepath.replace('\\', '/')
    
    def _log(self, message):
        timestamp = datetime.now().isoformat()
        full_message = f"[{timestamp}] {message}"
        
        if self.log_interval > 0:
            with self._log_lock:
                key = message.split(':')[0] if ':' in message else message
                now = time.time()
                if key in self._last_log_time:
                    if now - self._last_log_time[key] < self.log_interval:
                        return
                self._last_log_time[key] = now
        
        print(full_message, flush=True)
        
        if self.log_file:
            try:
                with self._log_lock:
                    with open(self.log_file, 'a', encoding='utf-8') as f:
                        f.write(full_message + '\n')
            except Exception as e:
                print(f"[警告] 写入日志文件失败: {e}", file=sys.stderr)
    
    def _should_exclude(self, filepath):
        if not self.exclude_patterns:
            return False
        
        rel_path = os.path.relpath(filepath, self.monitor_dir)
        rel_path_normalized = self._normalize_path(rel_path)
        basename = os.path.basename(filepath)
        
        for pattern in self.exclude_patterns:
            pattern_normalized = self._normalize_path(pattern)
            
            if self.exclude_mode == 'path':
                if fnmatch.fnmatch(rel_path_normalized, pattern_normalized):
                    return True
            elif self.exclude_mode == 'name':
                if fnmatch.fnmatch(basename, pattern):
                    return True
            else:
                if fnmatch.fnmatch(rel_path_normalized, pattern_normalized) or \
                   fnmatch.fnmatch(basename, pattern):
                    return True
        
        return False
    
    def _is_symlink(self, filepath):
        return os.path.islink(filepath)
    
    def _calculate_hash(self, filepath):
        try:
            if self._is_symlink(filepath):
                if not self.include_symlinks:
                    return None
                try:
                    target = os.readlink(filepath)
                    hash_obj = hashlib.new(self.hash_algorithm)
                    hash_obj.update(target.encode('utf-8'))
                    return hash_obj.hexdigest()
                except OSError as e:
                    self._log(f"  [警告] 无法读取符号链接 {filepath}: {e}")
                    return None
            
            hash_obj = hashlib.new(self.hash_algorithm)
            with open(filepath, 'rb') as f:
                while chunk := f.read(8192):
                    hash_obj.update(chunk)
            return hash_obj.hexdigest()
            
        except PermissionError as e:
            self._log(f"  [错误] 权限不足无法读取文件 {filepath}: {e}")
            return None
        except IsADirectoryError as e:
            self._log(f"  [错误] 路径是目录而非文件 {filepath}: {e}")
            return None
        except FileNotFoundError as e:
            self._log(f"  [错误] 文件不存在 {filepath}: {e}")
            return None
        except OSError as e:
            self._log(f"  [错误] 操作系统错误 {filepath}: {e}")
            return None
        except Exception as e:
            self._log(f"  [错误] 计算哈希失败 {filepath}: {type(e).__name__}: {e}")
            return None
    
    def _trigger_alert(self, event_type, filepath, old_hash=None, new_hash=None, source_path=None):
        timestamp = datetime.now().isoformat()
        alert_data = {
            "timestamp": timestamp,
            "event_type": event_type,
            "filepath": filepath,
            "old_hash": old_hash,
            "new_hash": new_hash,
            "hash_algorithm": self.hash_algorithm
        }
        if source_path:
            alert_data["source_path"] = source_path
        
        event_display = event_type.upper()
        if source_path:
            self._log(f"{event_display}: {filepath} (source: {source_path})")
        else:
            self._log(f"{event_display}: {filepath}")
        
        if old_hash is not None:
            self._log(f"  Old hash: {old_hash}")
        if new_hash is not None:
            self._log(f"  New hash: {new_hash}")
        
        if self.alert_script and os.path.exists(self.alert_script):
            self._execute_alert_script_with_retry(alert_data, event_type, filepath, old_hash, new_hash, timestamp)
    
    def _execute_alert_script_with_retry(self, alert_data, event_type, filepath, old_hash, new_hash, timestamp):
        env = os.environ.copy()
        env.update({
            "MONITOR_EVENT_TYPE": event_type,
            "MONITOR_FILEPATH": filepath,
            "MONITOR_OLD_HASH": old_hash or "",
            "MONITOR_NEW_HASH": new_hash or "",
            "MONITOR_TIMESTAMP": timestamp,
            "MONITOR_HASH_ALGORITHM": self.hash_algorithm
        })
        
        last_error = None
        for attempt in range(self.alert_retries):
            try:
                result = subprocess.run(
                    [self.alert_script, json.dumps(alert_data)],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                
                if result.returncode == 0:
                    if result.stdout:
                        self._log(f"  Alert script output: {result.stdout.strip()}")
                    if attempt > 0:
                        self._log(f"  [成功] 告警脚本在第 {attempt + 1} 次尝试后成功执行")
                    return
                else:
                    last_error = f"退出码 {result.returncode}"
                    if result.stderr:
                        last_error += f": {result.stderr.strip()}"
                    
            except subprocess.TimeoutExpired:
                last_error = "执行超时 (30秒)"
            except FileNotFoundError:
                last_error = "告警脚本不存在"
                break
            except Exception as e:
                last_error = f"{type(e).__name__}: {e}"
            
            if attempt < self.alert_retries - 1:
                wait_time = 2 ** attempt
                self._log(f"  [重试 {attempt + 1}/{self.alert_retries}] 告警脚本执行失败: {last_error}")
                self._log(f"    将在 {wait_time} 秒后重试...")
                time.sleep(wait_time)
        
        self._log(f"  [失败] 告警脚本在 {self.alert_retries} 次尝试后仍然失败: {last_error}")
    
    def _init_file_hashes_background(self):
        self._log(f"正在初始化文件哈希表 (监控目录: {self.monitor_dir})...")
        
        scanned_files = set()
        
        def walk_func(root):
            try:
                items = os.listdir(root)
            except (PermissionError, OSError):
                return
            
            for item in items:
                filepath = os.path.join(root, item)
                filepath_abs = os.path.abspath(filepath)
                
                if filepath_abs in scanned_files:
                    continue
                
                if self._should_exclude(filepath_abs):
                    continue
                
                is_symlink = self._is_symlink(filepath_abs)
                
                if is_symlink and not self.include_symlinks:
                    continue
                
                if os.path.isdir(filepath_abs):
                    if is_symlink and not self.include_symlinks:
                        continue
                    scanned_files.add(filepath_abs)
                    walk_func(filepath_abs)
                elif os.path.isfile(filepath_abs) or (is_symlink and self.include_symlinks):
                    scanned_files.add(filepath_abs)
                    file_hash = self._calculate_hash(filepath_abs)
                    if file_hash is not None:
                        with self.file_hashes_lock:
                            self.file_hashes[filepath_abs] = file_hash
        
        walk_func(self.monitor_dir)
        
        with self.file_hashes_lock:
            count = len(self.file_hashes)
        
        self._log(f"初始化完成，已扫描 {count} 个文件")
        self._init_complete.set()
    
    def start_init_background(self):
        self._init_thread = threading.Thread(target=self._init_file_hashes_background, daemon=True)
        self._init_thread.start()
    
    def start_worker(self):
        self.running = True
        self.worker_thread = threading.Thread(target=self._worker_loop, daemon=True)
        self.worker_thread.start()
        self._log("后台工作线程已启动")
    
    def stop_worker(self):
        self.running = False
        self.event_queue.put(None)
        if self.worker_thread:
            self.worker_thread.join(timeout=5)
    
    def _worker_loop(self):
        while self.running:
            try:
                event = self.event_queue.get(timeout=1.0)
                if event is None:
                    break
                self._process_event(event)
            except queue.Empty:
                continue
            except Exception as e:
                self._log(f"[错误] 工作线程异常: {e}")
    
    def _process_event(self, event):
        event_type = event['type']
        filepath = event.get('filepath')
        src_path = event.get('src_path')
        dest_path = event.get('dest_path')
        
        if event_type == 'created':
            self._handle_created(filepath)
        elif event_type == 'modified':
            self._handle_modified(filepath)
        elif event_type == 'deleted':
            self._handle_deleted(filepath)
        elif event_type == 'moved':
            self._handle_moved(src_path, dest_path)
    
    def _handle_created(self, filepath):
        with self.file_hashes_lock:
            if filepath in self.file_hashes:
                return
            
            new_hash = self._calculate_hash(filepath)
            if new_hash is not None:
                self.file_hashes[filepath] = new_hash
                self._trigger_alert("created", filepath, new_hash=new_hash)
    
    def _handle_modified(self, filepath):
        with self.file_hashes_lock:
            old_hash = self.file_hashes.get(filepath)
            new_hash = self._calculate_hash(filepath)
            
            if old_hash != new_hash and new_hash is not None:
                self.file_hashes[filepath] = new_hash
                self._trigger_alert("modified", filepath, old_hash=old_hash, new_hash=new_hash)
    
    def _handle_deleted(self, filepath):
        with self.file_hashes_lock:
            old_hash = self.file_hashes.pop(filepath, None)
            if old_hash is not None:
                self._trigger_alert("deleted", filepath, old_hash=old_hash)
    
    def _handle_moved(self, src_path, dest_path):
        with self.file_hashes_lock:
            old_hash = self.file_hashes.pop(src_path, None)
            new_hash = self._calculate_hash(dest_path)
            
            if old_hash is not None:
                if new_hash is not None:
                    self.file_hashes[dest_path] = new_hash
                self._trigger_alert("moved", dest_path, old_hash=old_hash, new_hash=new_hash, source_path=src_path)
            else:
                if new_hash is not None:
                    self.file_hashes[dest_path] = new_hash
                    self._trigger_alert("created", dest_path, new_hash=new_hash)
    
    def on_created(self, event: FileSystemEvent):
        if event.is_directory:
            return
        filepath = os.path.abspath(event.src_path)
        
        if not self.include_symlinks and self._is_symlink(filepath):
            return
        if self._should_exclude(filepath):
            return
        
        self.event_queue.put({
            'type': 'created',
            'filepath': filepath
        })
    
    def on_modified(self, event: FileSystemEvent):
        if event.is_directory:
            return
        filepath = os.path.abspath(event.src_path)
        
        if not self.include_symlinks and self._is_symlink(filepath):
            return
        if self._should_exclude(filepath):
            return
        
        self.event_queue.put({
            'type': 'modified',
            'filepath': filepath
        })
    
    def on_deleted(self, event: FileSystemEvent):
        if event.is_directory:
            return
        filepath = os.path.abspath(event.src_path)
        
        if not self.include_symlinks and self._is_symlink(filepath):
            return
        if self._should_exclude(filepath):
            return
        
        self.event_queue.put({
            'type': 'deleted',
            'filepath': filepath
        })
    
    def on_moved(self, event: FileSystemEvent):
        if event.is_directory:
            return
        src_path = os.path.abspath(event.src_path)
        dest_path = os.path.abspath(event.dest_path)
        
        src_excluded = self._should_exclude(src_path)
        dest_excluded = self._should_exclude(dest_path)
        src_is_symlink = self._is_symlink(src_path)
        dest_is_symlink = self._is_symlink(dest_path)
        
        if not self.include_symlinks:
            if src_is_symlink and dest_is_symlink:
                return
            if src_is_symlink and not dest_excluded:
                pass
            elif dest_is_symlink and not src_excluded:
                pass
            elif src_excluded and dest_excluded:
                return
        else:
            if src_excluded and dest_excluded:
                return
        
        self.event_queue.put({
            'type': 'moved',
            'src_path': src_path,
            'dest_path': dest_path
        })


def main():
    parser = argparse.ArgumentParser(description='实时监控目录文件变更并记录哈希变化')
    parser.add_argument('--dir', '-d', required=True, help='监控目录路径')
    parser.add_argument('--exclude', '-e', action='append', default=[],
                        help='排除模式（可多次使用），如：*.log、.DS_Store、subdir/*')
    parser.add_argument('--exclude-mode', '-m', default='both',
                        choices=['path', 'name', 'both'],
                        help='排除模式匹配方式：path(仅匹配相对路径)、name(仅匹配文件名)、both(两者都匹配，默认)')
    parser.add_argument('--algorithm', '-a', default='sha256',
                        choices=['md5', 'sha1', 'sha224', 'sha256', 'sha384', 'sha512'],
                        help='哈希算法（默认：sha256）')
    parser.add_argument('--alert-script', '-s', default=None,
                        help='告警脚本路径，将在事件发生时被调用')
    parser.add_argument('--alert-retries', '-r', type=int, default=3,
                        help='告警脚本失败时的重试次数（默认：3次）')
    parser.add_argument('--include-symlinks', action='store_true',
                        help='监控符号链接（默认：不监控，因为符号链接可能数量较多）')
    parser.add_argument('--log-file', '-l', default=None,
                        help='日志输出文件路径（同时输出到控制台和文件）')
    parser.add_argument('--log-interval', type=float, default=0,
                        help='相同类型日志的最小输出间隔（秒），0表示不限制（默认）')
    
    args = parser.parse_args()
    
    monitor_dir = args.dir
    if not os.path.exists(monitor_dir):
        print(f"错误：监控目录不存在: {monitor_dir}")
        exit(1)
    if not os.path.isdir(monitor_dir):
        print(f"错误：路径不是目录: {monitor_dir}")
        exit(1)
    
    print("=" * 70)
    print("文件监控工具已启动")
    print("=" * 70)
    print(f"监控目录: {os.path.abspath(monitor_dir)}")
    print(f"排除模式: {args.exclude if args.exclude else '无'}")
    print(f"排除模式匹配方式: {args.exclude_mode}")
    print(f"哈希算法: {args.algorithm}")
    print(f"告警脚本: {args.alert_script or '未配置'}")
    print(f"告警重试次数: {args.alert_retries}")
    print(f"监控符号链接: {'是' if args.include_symlinks else '否'}")
    print(f"日志文件: {args.log_file or '仅控制台'}")
    print(f"日志间隔: {args.log_interval}秒" if args.log_interval > 0 else "日志间隔: 无限制")
    print("=" * 70)
    print()
    
    print("步骤 1/3: 启动后台工作线程...")
    event_handler = AsyncFileMonitorHandler(
        monitor_dir=monitor_dir,
        exclude_patterns=args.exclude,
        exclude_mode=args.exclude_mode,
        hash_algorithm=args.algorithm,
        alert_script=args.alert_script,
        alert_retries=args.alert_retries,
        include_symlinks=args.include_symlinks,
        log_file=args.log_file,
        log_interval=args.log_interval
    )
    event_handler.start_worker()
    
    print("步骤 2/3: 启动文件系统监听...")
    observer = Observer()
    observer.schedule(event_handler, monitor_dir, recursive=True)
    observer.start()
    print("文件系统监听已启动")
    
    print("步骤 3/3: 后台初始化文件哈希表...")
    event_handler.start_init_background()
    
    print()
    print("=" * 70)
    print("系统就绪，正在监听文件变更事件... (按 Ctrl+C 停止)")
    print("=" * 70)
    print()
    
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\n\n正在停止监控...")
        print("  停止文件系统监听...")
        observer.stop()
        print("  停止后台工作线程...")
        event_handler.stop_worker()
        print("  等待所有任务完成...")
        observer.join()
    
    print("\n监控已停止")


if __name__ == "__main__":
    main()
