#!/usr/bin/env python3
import os
import time
import shutil
import subprocess
import threading
import sys


TEST_DIR = "test_monitor_complete"


def print_header(title):
    print("\n" + "=" * 70)
    print(f"  {title}")
    print("=" * 70)


def clean_test_dir():
    if os.path.exists(TEST_DIR):
        shutil.rmtree(TEST_DIR)
    os.makedirs(TEST_DIR)
    os.makedirs(os.path.join(TEST_DIR, "subdir"))
    os.makedirs(os.path.join(TEST_DIR, "exclude_me"))


def create_initial_files():
    print_header("创建初始测试文件")
    
    with open(os.path.join(TEST_DIR, "file1.txt"), 'w') as f:
        f.write("Hello World v1")
    print("  创建: file1.txt -> 'Hello World v1'")
    
    with open(os.path.join(TEST_DIR, "file2.log"), 'w') as f:
        f.write("This is a log file")
    print("  创建: file2.log -> 'This is a log file'")
    
    with open(os.path.join(TEST_DIR, "subdir", "file3.txt"), 'w') as f:
        f.write("Subdir file content")
    print("  创建: subdir/file3.txt -> 'Subdir file content'")
    
    with open(os.path.join(TEST_DIR, "exclude_me", "secret.txt"), 'w') as f:
        f.write("This should be excluded")
    print("  创建: exclude_me/secret.txt -> 'This should be excluded' (将被排除)")
    
    time.sleep(0.5)


def test_create_files():
    print_header("测试: 创建文件事件")
    
    filepath = os.path.join(TEST_DIR, "new_file.txt")
    with open(filepath, 'w') as f:
        f.write("New file content")
    print(f"  [操作] 创建文件: new_file.txt")
    print(f"  [期望] 监控工具应该捕获 CREATED 事件，显示新哈希值")
    time.sleep(1)


def test_modify_files():
    print_header("测试: 修改文件事件")
    
    filepath = os.path.join(TEST_DIR, "file1.txt")
    with open(filepath, 'w') as f:
        f.write("Hello World v2 - Modified!")
    print(f"  [操作] 修改文件: file1.txt")
    print(f"  [期望] 监控工具应该捕获 MODIFIED 事件，显示新旧哈希对比")
    time.sleep(1)


def test_delete_files():
    print_header("测试: 删除文件事件")
    
    filepath = os.path.join(TEST_DIR, "new_file.txt")
    if os.path.exists(filepath):
        os.remove(filepath)
    print(f"  [操作] 删除文件: new_file.txt")
    print(f"  [期望] 监控工具应该捕获 DELETED 事件，显示旧哈希值")
    time.sleep(1)


def test_move_files():
    print_header("测试: 移动/重命名文件事件")
    
    src = os.path.join(TEST_DIR, "file1.txt")
    dest = os.path.join(TEST_DIR, "file1_renamed.txt")
    if os.path.exists(src):
        os.rename(src, dest)
    print(f"  [操作] 移动/重命名: file1.txt -> file1_renamed.txt")
    print(f"  [期望] 监控工具应该捕获 MOVED 事件，显示源路径和新旧哈希")
    time.sleep(1)


def test_exclude_patterns():
    print_header("测试: 排除模式功能")
    
    log_file = os.path.join(TEST_DIR, "another.log")
    with open(log_file, 'w') as f:
        f.write("Another log file")
    print(f"  [操作] 创建文件: another.log (匹配 *.log 排除模式)")
    print(f"  [期望] 监控工具应该忽略此文件，不产生任何事件")
    
    secret_file = os.path.join(TEST_DIR, "exclude_me", "another_secret.txt")
    with open(secret_file, 'w') as f:
        f.write("Another secret")
    print(f"  [操作] 创建文件: exclude_me/another_secret.txt (匹配 exclude_me/* 排除模式)")
    print(f"  [期望] 监控工具应该忽略此文件，不产生任何事件")
    
    time.sleep(1)


def test_symlinks():
    print_header("测试: 符号链接功能 (需使用 --include-symlinks 参数)")
    
    target = os.path.join(TEST_DIR, "file2.log")
    symlink_path = os.path.join(TEST_DIR, "link_to_log")
    
    if os.path.exists(symlink_path):
        os.remove(symlink_path)
    
    try:
        os.symlink(target, symlink_path)
        print(f"  [操作] 创建符号链接: link_to_log -> file2.log")
        print(f"  [期望] 如果使用 --include-symlinks，将捕获 CREATED 事件")
        print(f"         如果未使用该参数，符号链接将被忽略")
    except Exception as e:
        print(f"  [警告] 创建符号链接失败: {e}")
    
    time.sleep(1)


def run_complete_test():
    clean_test_dir()
    
    print("\n" + "╔" + "═" * 68 + "╗")
    print("║" + " " * 20 + "文件监控工具完整测试套件" + " " * 20 + "║")
    print("╚" + "═" * 68 + "╝")
    
    print(f"\n测试目录: {os.path.abspath(TEST_DIR)}")
    print(f"\n测试前准备:")
    print("  1. 启动监控工具: python3 monitor.py --dir test_monitor_complete")
    print("                --exclude '*.log' --exclude 'exclude_me/*'")
    print("                --exclude-mode path --alert-script ./alert.sh")
    print("  2. 运行此测试脚本: python3 test_complete.py")
    print("\n" + "-" * 70)
    
    create_initial_files()
    time.sleep(1)
    
    print("\n" + "!" * 70)
    print("!  请确保监控工具已经启动，然后按回车键开始测试...")
    print("!" * 70)
    input()
    
    test_create_files()
    test_modify_files()
    test_delete_files()
    test_move_files()
    test_exclude_patterns()
    test_symlinks()
    
    print_header("测试操作完成")
    print("\n请查看监控工具的输出，验证以下内容:")
    print("  ✓ CREATED 事件: new_file.txt 创建时")
    print("  ✓ MODIFIED 事件: file1.txt 修改时 (显示新旧哈希对比)")
    print("  ✓ DELETED 事件: new_file.txt 删除时 (显示旧哈希)")
    print("  ✓ MOVED 事件: file1.txt 重命名为 file1_renamed.txt")
    print("  ✗ 排除功能: *.log 文件和 exclude_me/ 目录下的文件不应产生事件")
    print("\n测试完成!")


if __name__ == "__main__":
    run_complete_test()
