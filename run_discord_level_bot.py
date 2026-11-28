import discord
from discord.ext import commands, tasks
from discord import app_commands
import sqlite3
import random
import time
import os
import sys
import json
import asyncio

sys.stdout.reconfigure(encoding="utf-8")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.environ.get("DISCORD_BOT_CONFIG", os.path.join(BASE_DIR, "config.json"))
_CFG = {}
if os.path.exists(CONFIG_FILE):
    with open(CONFIG_FILE, "r", encoding="utf-8") as _f:
        _CFG = json.load(_f)

BOT_TOKEN = os.environ.get("DISCORD_BOT_TOKEN") or _CFG.get("bot_token", "")
GUILD_ID = int(os.environ.get("DISCORD_GUILD_ID") or _CFG.get("guild_id") or 0)

_CH = _CFG.get("channels", {})
_RL = _CFG.get("roles", {})

ROLE_MEMBER_ID = int(_RL.get("member", 0))
ROLE_KING_ID = int(_RL.get("king", 0))
ROLE_QUEEN_ID = int(_RL.get("queen", 0))
ROLE_CHANNEL_ID = int(_CH.get("role_select", 0))
WELCOME_CHANNEL_ID = int(_CH.get("welcome", 0))
BOT_CMD_CHANNEL_ID = int(_CH.get("bot_commands", 0))
AI_CHAT_CHANNEL_ID = int(_CH.get("ai_chat", 0))
AI_QA_CHANNEL_ID = int(_CH.get("ai_qa", 0))
RULES_CHANNEL_ID = int(_CH.get("rules", 0))
GENERAL_CHAT_CHANNEL_ID = int(_CH.get("general_chat", 0))
MEO_VAT_CHANNEL_ID = int(_CH.get("meo_vat", 0))
SHOWCASE_CHANNEL_ID = int(_CH.get("showcase", 0))
MEMBER_COUNTER_CHANNEL_ID = int(_CH.get("member_counter", 0))
LEVEL_UP_CHANNEL_ID = int(_CH.get("level_up", 0))

_TIER_ROLES = _CFG.get("level_tier_roles", {})
LEVEL_TIERS = [
    (50, "⚡ Master AI", int(_TIER_ROLES.get("50", 0))),
    (30, "👑 Lão Làng AI", int(_TIER_ROLES.get("30", 0))),
    (15, "🧠 Chuyên Gia AI", int(_TIER_ROLES.get("15", 0))),
    (5,  "💡 Biết Xài AI", int(_TIER_ROLES.get("5", 0))),
    (1,  "🐣 Gà AI", int(_TIER_ROLES.get("1", 0))),
]

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "discord_level_system.db")
TIPS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "thienmenh_tips_with_prompts.json")

# Load 170+ tips from Thien Menh
TIPS = []
if os.path.exists(TIPS_PATH):
    try:
        with open(TIPS_PATH, "r", encoding="utf-8") as f:
            TIPS = json.load(f)
        print(f"[OK] Đã nạp thành công {len(TIPS)} bài Mẹo Vặt AI từ Thiên Mệnh!", flush=True)
    except Exception as e:
        print(f"[!] Lỗi khi nạp tips: {e}", flush=True)

def get_tip_by_keyword(keyword: str = ""):
    if not TIPS:
        return None
    if not keyword:
        return random.choice(TIPS)
    kw = keyword.lower().strip()
    matches = [
        t for t in TIPS
        if kw in t.get("title", "").lower()
        or kw in t.get("topic", "").lower()
        or kw in t.get("tool", "").lower()
        or kw in t.get("desc", "").lower()
    ]
    if matches:
        return random.choice(matches)
    return random.choice(TIPS)

def build_meovat_embed(keyword: str = "") -> discord.Embed:
    tip = get_tip_by_keyword(keyword)
    if not tip:
        return discord.Embed(
            title="💡 Mẹo Vặt AI - Thiên Mệnh",
            description="Chưa có dữ liệu bài viết. Vui lòng truy cập [https://thienmenh.top/#page-meo-vat-ai](https://thienmenh.top/#page-meo-vat-ai)!",
            color=0x9B59B6
        )

    title = tip.get("title", "Mẹo Vặt AI")
    slug = tip.get("slug", "")
    url = tip.get("spa_url", f"https://thienmenh.top/#page-meo-vat-ai/item/{slug}")
    topic = tip.get("topic", "AI")
    tool = tip.get("tool", "")
    meta_str = f"{topic} • {tool}" if tool else topic
    desc = tip.get("desc", "")
    prompt = tip.get("prompt", "").strip()
    image_url = tip.get("image", "")

    embed = discord.Embed(
        title=f"💡 {title}",
        url=url,
        description=f"🏷️ **Chủ đề:** `{meta_str}`\n\n{desc}\n\n👉 [Xem chi tiết bài viết trên Thiên Mệnh ↗]({url})",
        color=0x9B59B6
    )
    if prompt:
        prompt_snippet = prompt if len(prompt) <= 900 else prompt[:895] + "..."
        embed.add_field(name="📝 Prompt Mẫu (Copy dùng ngay):", value=f"```text\n{prompt_snippet}\n```", inline=False)

    if image_url:
        embed.set_thumbnail(url=image_url)

    embed.set_footer(text="Thiên Mệnh • thienmenh.top/#page-meo-vat-ai • Gõ !meovat để lấy tip khác!")
    return embed

def init_db():
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            guild_id INTEGER,
            username TEXT,
            xp INTEGER DEFAULT 0,
            level INTEGER DEFAULT 0,
            message_count INTEGER DEFAULT 0,
            voice_seconds INTEGER DEFAULT 0,
            last_message_ts REAL DEFAULT 0
        )
    """)
    conn.commit()
    conn.close()

def xp_to_next_level(level: int) -> int:
    return 5 * (level ** 2) + 50 * level + 100

def calculate_level_from_xp(total_xp: int):
    lvl = 0
    xp_acc = 0
    while True:
        needed = xp_to_next_level(lvl)
        if total_xp >= xp_acc + needed:
            xp_acc += needed
            lvl += 1
        else:
            current_level_xp = total_xp - xp_acc
            return lvl, current_level_xp, needed

def get_role_tier_for_level(level: int):
    for min_lvl, name, role_id in LEVEL_TIERS:
        if level >= min_lvl:
            return min_lvl, name, role_id
    return 0, "🐣 Gà AI", 1571540596533760090

def render_progress_bar(current: int, total: int, length: int = 10) -> str:
    fraction = max(0.0, min(1.0, current / total)) if total > 0 else 0
    filled = int(round(fraction * length))
    bar = "█" * filled + "░" * (length - filled)
    return f"[{bar}] {int(fraction * 100)}%"

init_db()

intents = discord.Intents.default()
intents.message_content = True
intents.members = True

bot = commands.Bot(command_prefix=["!", "/", ".", "#"], intents=intents, help_command=None)

async def update_member_counter():
    try:
        guild = bot.get_guild(GUILD_ID)
        if not guild:
            return
        counter_ch = guild.get_channel(MEMBER_COUNTER_CHANNEL_ID)
        if not counter_ch:
            return
        count = guild.member_count
        new_name = f"👥︱Thành Viên: {count}"
        if counter_ch.name != new_name:
            await counter_ch.edit(name=new_name)
            print(f"[Counter] Đã cập nhật số lượng thành viên hiển thị: {count}", flush=True)
    except discord.RateLimited as re:
        print(f"[Counter RateLimit] {re}", flush=True)
    except Exception as e:
        print(f"[Counter Error] {e}", flush=True)

def build_rank_embed(target: discord.Member) -> discord.Embed:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT xp, level, message_count, voice_seconds FROM users WHERE user_id = ?", (target.id,))
    row = cur.fetchone()

    cur.execute("SELECT COUNT(*) FROM users WHERE xp > (SELECT COALESCE(xp, 0) FROM users WHERE user_id = ?)", (target.id,))
    rank_pos = cur.fetchone()[0] + 1
    conn.close()

    total_xp = row[0] if row else 0
    msg_count = row[2] if row else 0
    voice_mins = (row[3] // 60) if row else 0

    lvl, curr_xp, needed_xp = calculate_level_from_xp(total_xp)
    _, tier_name, _ = get_role_tier_for_level(lvl)

    embed = discord.Embed(
        title=f"📊 THẺ CẤP ĐỘ: {target.display_name}",
        color=0x3498DB
    )
    embed.set_thumbnail(url=target.display_avatar.url)
    embed.add_field(name="🏆 Xếp Hạng:", value=f"**Top #{rank_pos}**", inline=True)
    embed.add_field(name="⭐ Cấp Độ:", value=f"**Level {lvl}**", inline=True)
    embed.add_field(name="🎖️ Danh Hiệu:", value=f"**{tier_name}**", inline=True)
    embed.add_field(name="📈 Tiến Độ Lên Cấp:", value=f"{render_progress_bar(curr_xp, needed_xp)}\n({curr_xp:,} / {needed_xp:,} EXP)", inline=False)
    embed.add_field(name="💬 Tin nhắn đã gửi:", value=f"{msg_count:,} tin", inline=True)
    embed.add_field(name="🎙️ Thời gian Voice:", value=f"{voice_mins:,} phút", inline=True)
    embed.add_field(name="✨ Tổng EXP:", value=f"{total_xp:,} EXP", inline=True)
    embed.set_footer(text="AI - Biết Gì Chỉ Nấy • Giao lưu & Voice để tích lũy thêm EXP!")
    return embed

async def build_top_embed(guild: discord.Guild = None) -> discord.Embed:
    if guild is None:
        guild = bot.get_guild(GUILD_ID)

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT user_id, username, xp, level, message_count, voice_seconds FROM users ORDER BY xp DESC LIMIT 10")
    rows = cur.fetchall()
    conn.close()

    embed = discord.Embed(
        title="🏆 BẢNG XẾP HẠNG TOP 10 THÀNH VIÊN - AI BIẾT GÌ CHỈ NẤY",
        description="Vinh danh những thành viên hoạt động năng nổ nhất cộng đồng!\n",
        color=0xF1C40F
    )

    if not rows:
        embed.description += "\n*Chưa có thành viên nào tích lũy EXP. Hãy bắt đầu nhắn tin và voice ngay nhé!*"
        return embed

    async def get_user_display_name(uid: int, db_uname: str) -> str:
        if guild:
            m = guild.get_member(uid)
            if m:
                return m.display_name
            try:
                m = await guild.fetch_member(uid)
                return m.display_name
            except Exception:
                pass
        try:
            u = await bot.fetch_user(uid)
            return u.display_name or u.global_name or u.name
        except Exception:
            pass
        return db_uname or f"Thành viên {uid}"

    names = await asyncio.gather(*[get_user_display_name(row[0], row[1]) for row in rows])

    medals = ["🥇", "🥈", "🥉", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]
    for i, row in enumerate(rows):
        uid, uname, xp, lvl, msgs, voice_s = row
        display_name = names[i]
        _, tier_name, _ = get_role_tier_for_level(lvl)
        tier_str = f" • {tier_name}" if tier_name else ""
        medal = medals[i] if i < len(medals) else f"#{i+1}"
        embed.add_field(
            name=f"{medal} {display_name} (Cấp {lvl}{tier_str})",
            value=f"✨ **{xp:,} EXP** | 💬 {msgs:,} tin nhắn | 🎙️ {voice_s // 60:,} phút voice",
            inline=False
        )

    embed.set_footer(text="Bảng xếp hạng cập nhật tự động theo thời gian thực!")
    return embed

async def check_and_apply_level_roles(member: discord.Member, new_level: int):
    _, tier_name, tier_role_id = get_role_tier_for_level(new_level)
    if not tier_role_id:
        return None

    guild = member.guild
    target_role = guild.get_role(tier_role_id)
    if not target_role:
        return None

    level_role_ids = {r_id for _, _, r_id in LEVEL_TIERS}
    roles_to_remove = [r for r in member.roles if r.id in level_role_ids and r.id != tier_role_id]
    try:
        if roles_to_remove:
            await member.remove_roles(*roles_to_remove)
        if target_role not in member.roles:
            await member.add_roles(target_role)
            return tier_name
    except discord.Forbidden:
        print("[!] Bot chưa có quyền cao hơn Role để cấp", flush=True)
    except Exception as e:
        print(f"[!] Lỗi khi gán Role: {e}", flush=True)
    return None

def answer_ai_query(query: str, author_name: str) -> discord.Embed:
    q = query.lower()

    # Mẹo Vặt / Prompt Tra cứu từ Thiên Mệnh
    if any(k in q for k in ["mẹo vặt", "meo vat", "prompt", "gợi ý prompt", "xin prompt", "cách vẽ", "mẫu prompt"]):
        matched_tip = get_tip_by_keyword(query)
        if matched_tip:
            title = f"💡 Gợi Ý Mẹo Vặt AI: {matched_tip.get('title')}"
            desc = (
                f"Chào **{author_name}**! Trích xuất từ Thư viện Mẹo Vặt AI của **Thiên Mệnh**:\n\n"
                f"🏷️ **Phân loại:** `{matched_tip.get('topic')} • {matched_tip.get('tool')}`\n"
                f"💡 **Ý tưởng thực hiện:**\n{matched_tip.get('desc')}\n\n"
                f"👉 **Xem bài viết đầy đủ & sao chép prompt:**\n"
                f"[https://thienmenh.top/#page-meo-vat-ai/item/{matched_tip.get('slug')}](https://thienmenh.top/#page-meo-vat-ai/item/{matched_tip.get('slug')})\n\n"
                f"*(Bạn cũng có thể xem toàn bộ các bộ sưu tập tại kênh <#{MEO_VAT_CHANNEL_ID}> hoặc gõ `!meovat`)*"
            )
            embed = discord.Embed(title=title, description=desc, color=0x9B59B6)
            if matched_tip.get("image"):
                embed.set_thumbnail(url=matched_tip["image"])
            prompt = matched_tip.get("prompt", "").strip()
            if prompt:
                p_snip = prompt if len(prompt) <= 600 else prompt[:595] + "..."
                embed.add_field(name="📝 Prompt Mẫu:", value=f"```text\n{p_snip}\n```", inline=False)
            embed.set_footer(text="Thiên Mệnh • thienmenh.top/#page-meo-vat-ai")
            return embed

    # 1. MiniMax H3 / AI Video
    if any(k in q for k in ["minimax", "video", "h3", "hailuo", "runway", "kling", "luma"]):
        title = "🎬 Cẩm Nang Sinh Video AI & MiniMax Video-01 (H3)"
        desc = (
            f"Chào **{author_name}**! Về công nghệ tạo Video AI MiniMax H3:\n\n"
            "• **Cấu hình phần cứng yêu cầu:**\n"
            "  - Model MiniMax H3 gồm 3 thành phần siêu nặng: `Diffusion Model INT8` (~20 GB), `Qwen3-VL 32B Text Encoder` (~15 GB), và `VAE` (~5 GB). Tổng VRAM yêu cầu tối thiểu **~40 GB VRAM** để chạy mượt.\n"
            "  - Với card phổ thông như **RTX 3060/4060/4070/4080 (12GB - 16GB VRAM)**: Chạy cục bộ (Local) buộc phải stream dữ liệu qua khe PCIe (lowvram), tốc độ sẽ rất chậm (~30-45 phút cho video 5s) và dễ tràn RAM.\n"
            "• **Khuyến nghị tối ưu:**\n"
            "  - Nên sử dụng Cloud GPU trả phí theo giờ như **RunningHub.ai**, **RunPod**, hoặc **MassedCompute** (chọn GPU RTX 4090 24GB hoặc A100 80GB) để render trong 2-3 phút!\n"
            "  - Nếu làm việc cục bộ, ưu tiên các model video nhẹ hơn như **CogVideoX-2B/5B** hoặc **Wan 2.1 / AnimateDiff**."
        )
        color = 0x9B59B6

    # 2. ComfyUI Tiếng Việt
    elif any(k in q for k in ["tieng viet", "tiếng việt", "vietnamese", "translate", "dịch", "comfyui"]):
        title = "🇻🇳 Hướng Dẫn ComfyUI Bản Tiếng Việt Hoàn Chỉnh"
        desc = (
            f"Chào **{author_name}**! ComfyUI đã có bộ Extension Việt Hóa 100%:\n\n"
            "• **Tính năng:** Toàn bộ menu, chuột phải, thanh công cụ và hơn 500+ Node xử lý ảnh/video (kể cả Node MiniMax H3) đã được dịch nghĩa chuẩn kỹ thuật sang Tiếng Việt.\n"
            "• **Cách cài đặt:** Copy thư mục `ComfyUI-Vietnamese-Translator` vào thư mục `ComfyUI/custom_nodes/` và khởi động lại ComfyUI.\n"
            "• **Bật/Tắt:** Vào biểu tượng bánh răng ⚙️ Cài đặt ➔ Chọn mục Ngôn ngữ (Language) ➔ Chọn **Tiếng Việt (Vietnamese)**."
        )
        color = 0x2ECC71

    # 3. Bot Nhạc & Nghe Nhạc
    elif any(k in q for k in ["nhac", "nhạc", "music", "song", "play", "jockie", "phat nhac"]):
        title = "🎵 Cẩm Nang Nghe Nhạc Chill 24/7 với 4 Bot Jockie Music"
        desc = (
            f"Chào **{author_name}**! Server trang bị hệ thống **4 Bot Nhạc độc lập** phục vụ 4 phòng voice cùng lúc:\n\n"
            "• **Bước 1:** Tham gia vào một kênh Voice bất kỳ (Ví dụ: `🔊 Sảnh Chung` hoặc `🎵 Nghe Nhạc`).\n"
            "• **Bước 2:** Vào kênh <#1571539892855509104> và dùng lệnh:\n"
            "  - Gõ `/play <tên bài hát hoặc link YouTube/Spotify>`\n"
            "  - Hoặc dùng tiền tố: `m!play` (Bot 1), `m1!play` (Bot 2), `m2!play` (Bot 3), `m3!play` (Bot 4)\n"
            "• **Lệnh nhanh:** `m!pause`, `m!resume`, `m!skip`, `m!queue`, `m!stop`."
        )
        color = 0xE67E22

    # 4. Cấp độ, Level, EXP
    elif any(k in q for k in ["cap do", "cấp độ", "level", "exp", "xp", "rank", "top", "bang xep hang"]):
        title = "⭐ Hệ Thống Cấp Bậc & Danh Hiệu Thành Viên"
        desc = (
            f"Chào **{author_name}**! Máy chủ có hệ thống tính EXP tự động cực thú vị:\n\n"
            "• **Cách nhận EXP:**\n"
            "  - Nhắn tin trong các kênh chat (15 - 25 EXP/tin, giãn cách 45s để chống spam).\n"
            "  - Treo voice đàm đạo cùng anh em (15 EXP mỗi phút).\n"
            "• **5 Cấp bậc danh hiệu:**\n"
            "  - `🐣 Gà AI` (Level 1)\n"
            "  - `💡 Biết Xài AI` (Level 5)\n"
            "  - `🧠 Chuyên Gia AI` (Level 15)\n"
            "  - `👑 Lão Làng AI` (Level 30)\n"
            "  - `⚡ Master AI` (Level 50)\n"
            "• **Xem thông tin:** Gõ `!rank` để xem thẻ cá nhân hoặc `!top` để xem Top 10 cao thủ!"
        )
        color = 0x3498DB

    # 5. Role King / Queen
    elif any(k in q for k in ["king", "queen", "vua", "hoang hau", "hoàng hậu", "role"]):
        title = "👑 Nhận Danh Hiệu King & Queen"
        desc = (
            f"Chào **{author_name}**! Bạn có thể tự do chọn nhận danh hiệu riêng:\n\n"
            "• Truy cập ngay kênh <#1571539825377550537>.\n"
            "• Bấm nút 👑 **Nhận Role King** hoặc 👸 **Nhận Role Queen**.\n"
            "• Bot sẽ lập tức gán danh hiệu màu sắc lộng lẫy vào hồ sơ cá nhân của bạn!"
        )
        color = 0xF1C40F

    # 6. OwO Bot Guide
    elif any(k in q for k in ["owo", "hunt", "nuoi thu", "choi owo"]):
        title = "🐾 Hướng Dẫn Nhanh Chơi Bot OwO"
        desc = (
            f"Chào **{author_name}**! Về cách chơi OwO mini-game trong server:\n\n"
            "• **Đi săn thú:** Gõ `owo hunt` (hoặc `w h`) để bắt pet ảo.\n"
            "• **Điểm danh:** `owo daily` để nhận tiền hàng ngày, `owo pray` để cầu may.\n"
            "• **Xem tiền:** `owo cash` (hoặc `w money`), bán thú lấy tiền: `owo sell all`.\n"
            "• **Xem sở thú:** `owo zoo` để ngắm bộ sưu tập pet của bạn.\n"
            "• **Thử vận may:** `owo cf <tiền>` (Tung đồng xu) hoặc `owo slot <tiền>` (Quay hũ).\n"
            "⚠️ **Lưu ý:** Nếu OwO gửi ảnh có mã xác thực (CAPTCHA), hãy gõ lại mã ngay, không được spam lệnh kẻo bị khóa nick vĩnh viễn!\n\n"
            "👉 Đọc cẩm nang đầy đủ đã được ghim tại <#1571539892855509104>!"
        )
        color = 0xFF69B4

    # 6. Default greeting & general AI guidance
    else:
        title = "🤖 Trợ Lý AI - Biết Gì Chỉ Nấy Sẵn Sàng Hỗ Trợ!"
        desc = (
            f"Xin chào **{author_name}**! Em là Bot trợ lý của cộng đồng **AI - Biết Gì Chỉ Nấy**.\n\n"
            "Em có thể giúp bạn giải đáp mọi thắc mắc về:\n"
            "• 💡 **Mẹo Vặt AI & Prompt Mẫu:** 170+ công thức prompt tại kênh <#1571556020172623912> (gõ `!meovat`).\n"
            "• 🎬 **MiniMax H3 / AI Video:** Yêu cầu VRAM, tối ưu hóa phần cứng, workflow.\n"
            "• 🇻🇳 **ComfyUI Tiếng Việt:** Gói dịch giao diện, giải thích ý nghĩa các Node.\n"
            "• 🎵 **Dàn 4 Bot Nhạc Jockie Music:** Thư giãn cùng âm nhạc chất lượng cao.\n"
            "• ⭐ **EXP & Thẻ Cấp Độ:** Tích lũy EXP nhận danh hiệu cao quý (`!rank`, `!top`).\n\n"
            f"👉 Đặt câu hỏi chi tiết về AI tại <#{AI_QA_CHANNEL_ID}> hoặc <#{AI_CHAT_CHANNEL_ID}> nhé!"
        )
        color = 0x34495E

    embed = discord.Embed(title=title, description=desc, color=color)
    embed.set_footer(text="Cộng đồng AI - Biết Gì Chỉ Nấy • Hỏi là đáp, biết gì chỉ nấy!")
    return embed

@bot.event
async def on_ready():
    print(f"[OK] Bot 'Biết Gì Chỉ Nấy' đã Online: {bot.user} (ID: {bot.user.id})", flush=True)
    print(f"[OK] Đang hoạt động trên máy chủ ID: {GUILD_ID}", flush=True)

    try:
        guild_obj = discord.Object(id=GUILD_ID)
        bot.tree.copy_global_to(guild=guild_obj)
        synced = await bot.tree.sync(guild=guild_obj)
        print(f"[OK] Đã đồng bộ {len(synced)} lệnh Slash (/) vào máy chủ thành công!", flush=True)
    except Exception as e:
        print(f"[!] Lỗi đồng bộ Slash Commands: {e}", flush=True)

    # Cập nhật số lượng thành viên thời gian thực
    await update_member_counter()

    if not voice_exp_tracker.is_running():
        voice_exp_tracker.start()

    if not periodic_counter_check.is_running():
        periodic_counter_check.start()

# Event: on_member_join (Auto-Welcome & Auto-Role & Counter update)
@bot.event
async def on_member_join(member: discord.Member):
    if member.guild.id != GUILD_ID:
        return

    print(f"[Member Join] {member.name} (ID: {member.id}) vừa tham gia máy chủ!", flush=True)

    # Cập nhật số lượng thành viên lên đồng hồ hiển thị
    await update_member_counter()

    # 1. Tự động cấp Role "🌱 Thành Viên" & "🐣 Gà AI"
    try:
        guild = member.guild
        member_role = guild.get_role(ROLE_MEMBER_ID)
        chicken_role = guild.get_role(1571540596533760090)
        roles_to_add = []
        if member_role and member_role not in member.roles:
            roles_to_add.append(member_role)
        if chicken_role and chicken_role not in member.roles:
            roles_to_add.append(chicken_role)
        if roles_to_add:
            await member.add_roles(*roles_to_add)
            print(f"[Auto-Role] Đã cấp vai trò thành viên cho {member.name}", flush=True)
    except Exception as e:
        print(f"[!] Lỗi auto-role: {e}", flush=True)

    # 2. Gửi thiệp chào mừng tại kênh #👋thành-viên-mới
    try:
        welcome_channel = member.guild.get_channel(WELCOME_CHANNEL_ID)
        if welcome_channel:
            embed = discord.Embed(
                title="🎉 CHÀO MỪNG THÀNH VIÊN MỚI! 🎉",
                description=(
                    f"Chào mừng {member.mention} đã đến với mái nhà chung **{member.guild.name}**!\n"
                    f"Bạn là thành viên thứ **{member.guild.member_count}** của cộng đồng!\n\n"
                    "👉 **Một số điểm bắt đầu hữu ích dành cho bạn:**\n"
                    f"• 📜 **Nội quy máy chủ:** Xem tại <#{RULES_CHANNEL_ID}>\n"
                    f"• 🎭 **Nhận danh hiệu King / Queen:** Bấm nhận tại <#{ROLE_CHANNEL_ID}>\n"
                    f"• 💡 **Kho Mẹo Vặt AI & Prompt:** Khám phá tại <#{MEO_VAT_CHANNEL_ID}>\n"
                    f"• 💬 **Kênh trò chuyện chung:** Giao lưu làm quen tại <#{GENERAL_CHAT_CHANNEL_ID}>\n"
                    f"• 🤖 **Kênh dùng bot:** Xem thẻ rank `!rank`, bốc prompt `!meovat` tại <#{BOT_CMD_CHANNEL_ID}>\n"
                    "• 🎵 **Kênh nghe nhạc:** Thư giãn cùng 4 bot Jockie Music tại các phòng voice!"
                ),
                color=0x2ECC71
            )
            embed.set_thumbnail(url=member.display_avatar.url)
            embed.set_footer(text="Chúc bạn có những trải nghiệm học hỏi và kết nối tuyệt vời tại đây!")
            await welcome_channel.send(content=f"Chào mừng {member.mention}! ✨", embed=embed)
    except Exception as e:
        print(f"[!] Lỗi gửi thiệp chào mừng: {e}", flush=True)

@bot.event
async def on_member_remove(member: discord.Member):
    if member.guild.id == GUILD_ID:
        await update_member_counter()

@tasks.loop(minutes=10)
async def periodic_counter_check():
    await update_member_counter()

# Slash Command: /meovat
@bot.tree.command(name="meovat", description="Nhận ngẫu nhiên hoặc tìm kiếm Prompt & Mẹo Vặt AI từ Thiên Mệnh")
@app_commands.describe(chude="Chủ đề bạn muốn tìm (vd: chân dung, anime, thiết kế, sản phẩm, fastfood...)")
async def slash_meovat(interaction: discord.Interaction, chude: str = ""):
    embed = build_meovat_embed(chude)
    await interaction.response.send_message(embed=embed)

# Prefix Command: !meovat / !tip / !prompt
@bot.command(name="meovat", aliases=["tip", "prompt", "meo", "tips"])
async def cmd_meovat(ctx, *, chude: str = ""):
    embed = build_meovat_embed(chude)
    await ctx.send(embed=embed)

# Slash Command: /rank
@bot.tree.command(name="rank", description="Xem thẻ cấp độ, kinh nghiệm (EXP) và danh hiệu của bạn")
@app_commands.describe(member="Thành viên bạn muốn xem (để trống nếu muốn xem chính bạn)")
async def slash_rank(interaction: discord.Interaction, member: discord.Member = None):
    target = member or interaction.user
    embed = build_rank_embed(target)
    await interaction.response.send_message(embed=embed)

# Slash Command: /top
@bot.tree.command(name="top", description="Xem Bảng Xếp Hạng Top 10 thành viên năng nổ nhất")
async def slash_top(interaction: discord.Interaction):
    await interaction.response.defer()
    embed = await build_top_embed(interaction.guild)
    await interaction.followup.send(embed=embed)

# Prefix Commands: !rank / !top (supports !, /, ., # prefixes)
@bot.command(name="rank", aliases=["level", "capdo", "xp"])
async def cmd_rank(ctx, member: discord.Member = None):
    target = member or ctx.author
    embed = build_rank_embed(target)
    await ctx.send(embed=embed)

@bot.command(name="top", aliases=["leaderboard", "bxh", "xephang"])
async def cmd_top(ctx):
    async with ctx.typing():
        embed = await build_top_embed(ctx.guild)
        await ctx.send(embed=embed)

@bot.command(name="bot", aliases=["help", "trogiup", "ai"])
async def cmd_help_ai(ctx, *, query: str = ""):
    embed = answer_ai_query(query, ctx.author.display_name)
    await ctx.send(embed=embed)

@bot.event
async def on_message(message: discord.Message):
    if message.author.bot or not message.guild:
        return

    # 1. Tự động thả cảm xúc cổ vũ cho bài khoe thành quả trong kênh #🚀khoe-thành-quả-showcase
    if message.channel.id == SHOWCASE_CHANNEL_ID:
        try:
            for em in ["🔥", "⭐", "❤️"]:
                await message.add_reaction(em)
                await asyncio.sleep(0.3)
            print(f"[Showcase] Đã thả cảm xúc cổ vũ bài đăng của {message.author.name}", flush=True)
        except Exception as e:
            print(f"[Showcase Reaction Error] {e}", flush=True)

    content_clean = message.content.strip()

    # Xử lý các lệnh prefix (!rank, /rank, !top, !meovat, v.v.)
    await bot.process_commands(message)

    # Nếu người dùng tag Bot hoặc nhắn hỏi trong kênh hỏi đáp AI
    is_mentioned = bot.user in message.mentions
    is_ai_channel = message.channel.id in [AI_CHAT_CHANNEL_ID, AI_QA_CHANNEL_ID]
    is_command = any(content_clean.startswith(p) for p in ["!", "/", ".", "#", "m!", "m1!", "m2!", "m3!"])

    if (is_mentioned or is_ai_channel) and not is_command and len(content_clean) > 0:
        query_text = content_clean.replace(f"<@{bot.user.id}>", "").replace(f"<@!{bot.user.id}>", "").strip()
        async with message.channel.typing():
            embed_reply = answer_ai_query(query_text, message.author.display_name)
            await message.reply(embed=embed_reply)

    # Tính điểm EXP khi chat
    user_id = message.author.id
    now = time.time()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT xp, level, message_count, last_message_ts FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()

    if not row:
        xp = 0
        lvl = 0
        msg_count = 0
        last_ts = 0
        cur.execute("INSERT INTO users (user_id, guild_id, username, xp, level, message_count, last_message_ts) VALUES (?, ?, ?, 0, 0, 0, 0)",
                    (user_id, message.guild.id, message.author.display_name))
        conn.commit()
    else:
        xp, lvl, msg_count, last_ts = row

    if now - last_ts >= 45:
        earned_xp = random.randint(15, 25)
        new_xp = xp + earned_xp
        new_lvl, _, _ = calculate_level_from_xp(new_xp)
        cur.execute("UPDATE users SET xp = ?, level = ?, message_count = message_count + 1, last_message_ts = ?, username = ? WHERE user_id = ?",
                    (new_xp, new_lvl, now, message.author.display_name, user_id))
        conn.commit()

        if new_lvl > lvl:
            unlocked_title = await check_and_apply_level_roles(message.author, new_lvl)
            embed = discord.Embed(
                title="🎉 THĂNG CẤP THÀNH VIÊN! 🎉",
                description=f"Chúc mừng **{message.author.mention}** đã đạt **Level {new_lvl}**!",
                color=0xF1C40F
            )
            if unlocked_title:
                embed.add_field(name="🎖️ Danh Hiệu Mới Đã Mở Khóa:", value=f"**{unlocked_title}**", inline=False)
            embed.set_thumbnail(url=message.author.display_avatar.url)
            embed.set_footer(text="AI - Biết Gì Chỉ Nấy • Hãy tiếp tục giao lưu và chia sẻ nhé!")
            try:
                target_ch = bot.get_channel(LEVEL_UP_CHANNEL_ID) or message.channel
                await target_ch.send(content=f"🎉 Chúc mừng {message.author.mention} thăng cấp!", embed=embed)
            except Exception:
                pass
    else:
        cur.execute("UPDATE users SET message_count = message_count + 1 WHERE user_id = ?", (user_id,))
        conn.commit()

    conn.close()

@tasks.loop(seconds=60)
async def voice_exp_tracker():
    guild = bot.get_guild(GUILD_ID)
    if not guild:
        return

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    for vc in guild.voice_channels:
        for member in vc.members:
            if member.bot:
                continue
            earned_xp = 15
            user_id = member.id

            cur.execute("SELECT xp, level FROM users WHERE user_id = ?", (user_id,))
            row = cur.fetchone()
            if not row:
                cur.execute("INSERT INTO users (user_id, guild_id, username, xp, level, voice_seconds) VALUES (?, ?, ?, ?, 0, 60)",
                            (user_id, guild.id, member.display_name, earned_xp))
                new_xp = earned_xp
                lvl = 0
            else:
                xp, lvl = row
                new_xp = xp + earned_xp
                cur.execute("UPDATE users SET xp = ?, voice_seconds = voice_seconds + 60, username = ? WHERE user_id = ?",
                            (new_xp, member.display_name, user_id))

            new_lvl, _, _ = calculate_level_from_xp(new_xp)
            if new_lvl > lvl:
                cur.execute("UPDATE users SET level = ? WHERE user_id = ?", (new_lvl, user_id))
                unlocked_title = await check_and_apply_level_roles(member, new_lvl)
                target_ch = bot.get_channel(LEVEL_UP_CHANNEL_ID)
                if target_ch:
                    embed = discord.Embed(
                        title="🎉 THĂNG CẤP THÀNH VIÊN (VOICE EXP)! 🎉",
                        description=f"Chúc mừng **{member.mention}** đã đạt **Level {new_lvl}** khi tham gia phòng thoại!",
                        color=0xF1C40F
                    )
                    if unlocked_title:
                        embed.add_field(name="🎖️ Danh Hiệu Mới Đã Mở Khóa:", value=f"**{unlocked_title}**", inline=False)
                    embed.set_thumbnail(url=member.display_avatar.url)
                    embed.set_footer(text="AI - Biết Gì Chỉ Nấy • Treo voice học tập & làm việc cùng nhau!")
                    try:
                        await target_ch.send(content=f"🎉 Chúc mừng {member.mention} thăng cấp!", embed=embed)
                    except Exception:
                        pass

    conn.commit()
    conn.close()

@bot.event
async def on_interaction(interaction: discord.Interaction):
    if interaction.type != discord.InteractionType.component:
        return

    custom_id = interaction.data.get("custom_id")
    guild = interaction.guild
    member = interaction.user

    if not guild or not isinstance(member, discord.Member):
        return

    king_role = guild.get_role(ROLE_KING_ID)
    queen_role = guild.get_role(ROLE_QUEEN_ID)

    if not king_role or not queen_role:
        await interaction.response.send_message("Lỗi: Không tìm thấy Role King hoặc Queen trong máy chủ.", ephemeral=True)
        return

    try:
        if custom_id == "role_king":
            if king_role in member.roles:
                await member.remove_roles(king_role)
                await interaction.response.send_message("Đã hủy bỏ danh hiệu 👑 **King** của bạn.", ephemeral=True)
            else:
                await member.add_roles(king_role)
                if queen_role in member.roles:
                    await member.remove_roles(queen_role)
                await interaction.response.send_message("🎉 Chúc mừng bạn đã nhận danh hiệu 👑 **King** tại **AI - Biết Gì Chỉ Nấy**!", ephemeral=True)
                print(f"[Role Button] {member.name} -> King", flush=True)

        elif custom_id == "role_queen":
            if queen_role in member.roles:
                await member.remove_roles(queen_role)
                await interaction.response.send_message("Đã hủy bỏ danh hiệu 👸 **Queen** của bạn.", ephemeral=True)
            else:
                await member.add_roles(queen_role)
                if king_role in member.roles:
                    await member.remove_roles(king_role)
                await interaction.response.send_message("🎉 Chúc mừng bạn đã nhận danh hiệu 👸 **Queen** tại **AI - Biết Gì Chỉ Nấy**!", ephemeral=True)
                print(f"[Role Button] {member.name} -> Queen", flush=True)

    except discord.Forbidden:
        await interaction.response.send_message("⚠️ Bot chưa có quyền gán Role này. Vui lòng vào Cài Đặt Máy Chủ > Vai Trò và kéo Role của Bot lên trên Role King/Queen.", ephemeral=True)
    except Exception as e:
        await interaction.response.send_message(f"Có lỗi: {e}", ephemeral=True)

if __name__ == "__main__":
    if not BOT_TOKEN:
        raise SystemExit("Missing DISCORD_BOT_TOKEN env var or bot_token in config.json")
    bot.run(BOT_TOKEN)
