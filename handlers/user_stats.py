from services.vocab_service import get_vocab_stats


def get_stats_message(user_id: str) -> str:
    stats = get_vocab_stats(user_id)
    return (
        "📊 我的單字庫\n\n"
        f"📚 總單字數：{stats['total']} 個\n"
        f"🗓️ 本週新增（{stats['week_start']}-{stats['week_end']}）：{stats['this_week']} 個"
    )
