"""Test full Douyin download flow via API."""
import httpx
import time

# 1. 解析抖音视频
url = 'https://www.douyin.com/video/6961737553342991651'
resp = httpx.post('http://127.0.0.1:8000/api/v1/parse', json={'url': url}, timeout=120)
data = resp.json().get('data', {})
print('解析结果:')
print('  title:', data.get('title', '')[:30])
print('  is_mock:', data.get('is_mock'))
print('  parse_source:', data.get('parse_source'))

items = data.get('items', [])
if items:
    item = items[0]
    extra = item.get('extra', {}) or {}
    print('  direct_url:', (extra.get('direct_url') or '')[:60])
    print('  native:', extra.get('native'))
    
    # 2. 下载（只传 url，服务端会重新解析并写入 item_extra）
    download_params = {
        'url': url,
        'media_type': 'video',
        'quality': 'original',
    }
    print()
    print('开始下载...')
    t0 = time.time()
    resp2 = httpx.post('http://127.0.0.1:8000/api/v1/downloads', json=download_params, timeout=120)
    dl_data = resp2.json().get('data', {})
    task_ids = [t['id'] for t in dl_data.get('tasks', [])]
    print(f'  下载任务已创建: {task_ids}')
    
    if task_ids:
        tid = task_ids[0]
        for i in range(60):
            time.sleep(2)
            r = httpx.get(f'http://127.0.0.1:8000/api/v1/tasks/{tid}', timeout=10)
            td = r.json()
            status = td.get('status')
            progress = td.get('progress', 0)
            speed = td.get('speed')
            print(f'  状态: {status}, 进度: {progress:.1f}%, 速度: {speed}')
            if status in ('success', 'failed'):
                elapsed = time.time() - t0
                print(f'  最终: {status}, 耗时: {elapsed:.1f}s')
                err = td.get('error_message')
                if err:
                    print(f'  错误: {err[:200]}')
                break
