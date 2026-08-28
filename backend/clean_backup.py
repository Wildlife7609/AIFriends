import json
import os

BACKEND_DIR = os.path.dirname(os.path.abspath(__file__))
INPUT_FILE = os.path.join(BACKEND_DIR, 'backup.json')
OUTPUT_FILE = os.path.join(BACKEND_DIR, 'clean_data.json')

# 只保留用户和角色相关的模型
ALLOWED_MODELS = {
    'auth.user',
    'web.userprofile',
    'web.character',
    'web.characterdetail',
}

def main():
    if not os.path.exists(INPUT_FILE):
        print(f"❌ 找不到输入文件: {INPUT_FILE}")
        return

    with open(INPUT_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)

    clean_data = []
    stats = {}

    for item in data:
        model = item.get('model')
        if model in ALLOWED_MODELS:
            # 如果是角色卡，将聊天次数重置为 0
            if model == 'web.character':
                item['fields']['chat_count'] = 0
            
            clean_data.append(item)
            stats[model] = stats.get(model, 0) + 1

    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(clean_data, f, ensure_ascii=False, indent=2)

    print("=" * 50)
    print("✅ 过滤提取完成！数据已保存至 clean_data.json")
    print("=" * 50)
    print("📊 保留数据统计:")
    for model, count in stats.items():
        print(f"  • {model}: {count} 条")
    print(f"  • 总计: {len(clean_data)} 条核心数据")
    print("=" * 50)

if __name__ == '__main__':
    main()
