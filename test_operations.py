#!/usr/bin/env python3
import os
import time
import argparse


def create_test_directory():
    test_dir = "test_monitor_dir"
    if not os.path.exists(test_dir):
        os.makedirs(test_dir)
    print(f"测试目录已创建: {os.path.abspath(test_dir)}")
    return test_dir


def simulate_operations(test_dir):
    print("\n" + "="*60)
    print("开始模拟文件操作...")
    print("="*60)
    
    file1 = os.path.join(test_dir, "test_file1.txt")
    file2 = os.path.join(test_dir, "test_file2.txt")
    file3 = os.path.join(test_dir, "subdir", "test_file3.txt")
    
    print("\n[操作 1/5] 创建子目录...")
    subdir = os.path.join(test_dir, "subdir")
    if not os.path.exists(subdir):
        os.makedirs(subdir)
    time.sleep(0.5)
    
    print("\n[操作 2/5] 创建文件 test_file1.txt...")
    content1 = "这是初始内容 v1.0"
    with open(file1, 'w', encoding='utf-8') as f:
        f.write(content1)
    print(f"    内容: '{content1}'")
    time.sleep(1)
    
    print("\n[操作 3/5] 创建文件 test_file2.txt...")
    content2 = "另一个测试文件"
    with open(file2, 'w', encoding='utf-8') as f:
        f.write(content2)
    print(f"    内容: '{content2}'")
    time.sleep(1)
    
    print("\n[操作 4/5] 修改 test_file1.txt 内容...")
    content1_modified = "这是修改后的内容 v2.0 - 增加了更多内容"
    with open(file1, 'w', encoding='utf-8') as f:
        f.write(content1_modified)
    print(f"    新内容: '{content1_modified}'")
    time.sleep(1)
    
    print("\n[操作 5/5] 创建子目录中的文件 test_file3.txt...")
    content3 = "子目录中的测试文件"
    with open(file3, 'w', encoding='utf-8') as f:
        f.write(content3)
    print(f"    内容: '{content3}'")
    time.sleep(1)
    
    print("\n" + "="*60)
    print("等待 2 秒后进行删除操作...")
    print("="*60)
    time.sleep(2)
    
    print("\n[删除操作 1/3] 删除 test_file2.txt...")
    if os.path.exists(file2):
        os.remove(file2)
        print(f"    已删除: {file2}")
    time.sleep(1)
    
    print("\n[删除操作 2/3] 再次修改 test_file1.txt...")
    content1_final = "最终版本 v3.0"
    with open(file1, 'w', encoding='utf-8') as f:
        f.write(content1_final)
    print(f"    最终内容: '{content1_final}'")
    time.sleep(1)
    
    print("\n[删除操作 3/3] 删除 test_file3.txt...")
    if os.path.exists(file3):
        os.remove(file3)
        print(f"    已删除: {file3}")
    time.sleep(1)
    
    print("\n" + "="*60)
    print("所有模拟操作已完成！")
    print("="*60)
    
    print("\n当前测试目录内容:")
    for root, dirs, files in os.walk(test_dir):
        level = root.replace(test_dir, '').count(os.sep)
        indent = ' ' * 2 * level
        print(f"{indent}{os.path.basename(root)}/")
        sub_indent = ' ' * 2 * (level + 1)
        for file in files:
            filepath = os.path.join(root, file)
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read()
            print(f"{sub_indent}{file}: '{content}'")


def main():
    parser = argparse.ArgumentParser(description='模拟文件创建、修改、删除操作')
    parser.add_argument('--dir', '-d', default='test_monitor_dir', help='测试目录路径')
    args = parser.parse_args()
    
    test_dir = args.dir
    if not os.path.exists(test_dir):
        os.makedirs(test_dir)
    
    simulate_operations(test_dir)


if __name__ == "__main__":
    main()
