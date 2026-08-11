#!/usr/bin/env python3
"""WMS 语义化智能仓储 Agent — 统一起动脚本

使用方法:
    python run.py              # 启动 API 服务
    python run.py --frontend   # 启动 React 前端 (Vite dev server)
    python run.py --all        # 同时启动 API 和前端
    python run.py --test       # 运行全部测试
"""
import subprocess
import sys
import os
import argparse

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, PROJECT_ROOT)


def run_api():
    """启动 FastAPI 服务"""
    print("🚀 启动 API 服务 (http://localhost:8501)...")
    os.chdir(PROJECT_ROOT)
    subprocess.run([sys.executable, "-m", "api.server"], check=True)


def run_frontend():
    """启动 React + Vite 前端 (开发模式, 端口 8502)"""
    print("🎨 启动 React 前端 (http://localhost:8502)...")
    fe_dir = os.path.join(PROJECT_ROOT, "frontend_web")
    if not os.path.exists(os.path.join(fe_dir, "node_modules")):
        print("⏳ 首次运行: 安装前端依赖 npm install ...")
        subprocess.run(["npm", "install", "--no-audit", "--no-fund"], check=True, cwd=fe_dir)
    subprocess.run(["npm", "run", "dev"], check=True, cwd=fe_dir)


def run_tests():
    """运行全部模块测试"""
    test_dir = os.path.join(PROJECT_ROOT, "tests")
    test_files = sorted([
        f for f in os.listdir(test_dir)
        if f.startswith("test_") and f.endswith(".py")
    ])
    
    all_passed = True
    for tf in test_files:
        print(f"\n{'=' * 60}")
        print(f"运行测试: {tf}")
        print(f"{'=' * 60}")
        result = subprocess.run(
            [sys.executable, os.path.join(test_dir, tf)],
            capture_output=True, text=True, cwd=PROJECT_ROOT,
        )
        print(result.stdout)
        if result.returncode != 0:
            print(f"❌ {tf} 失败")
            all_passed = False
        else:
            print(f"✅ {tf} 通过")
    
    if all_passed:
        print("\n🎉 全部测试通过！")
    else:
        print("\n⚠️ 部分测试失败")


def run_all():
    """同时启动 API 和前端"""
    import threading
    
    api_thread = threading.Thread(target=run_api, daemon=True)
    frontend_thread = threading.Thread(target=run_frontend, daemon=True)
    
    api_thread.start()
    frontend_thread.start()
    
    print("✅ API (8501) + 前端 (8502) 已启动")
    print("按 Ctrl+C 停止")
    
    try:
        api_thread.join()
        frontend_thread.join()
    except KeyboardInterrupt:
        print("\n👋 停止服务")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="WMS 语义化智能仓储 Agent")
    parser.add_argument("--api", action="store_true", help="启动 API 服务")
    parser.add_argument("--frontend", action="store_true", help="启动 React 前端 (Vite dev server)")
    parser.add_argument("--all", action="store_true", help="同时启动 API 和前端")
    parser.add_argument("--test", action="store_true", help="运行全部测试")
    
    args = parser.parse_args()
    
    if args.test:
        run_tests()
    elif args.all:
        run_all()
    elif args.frontend:
        run_frontend()
    elif args.api:
        run_api()
    else:
        # 默认: 启动 API
        run_api()
