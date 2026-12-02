"""Lower legacy script commands to the standard PyMO text format."""
import re
from collections import Counter


class Review(ValueError):
    """Source behavior needs a verified translation."""


VARIABLES = {
    "mo1": {"F88": "FMONTH", "F89": "FDATE", "F91": "FSEL"},
    "mo2": {"F8": "FMONTH", "F9": "FDATE", "F11": "FSEL"},
}
COMMON = {
    "label": ("label", 1), "change": ("change", 1), "goto": ("goto", 1),
    "EXT_CALL": ("call", 1), "scroll": ("scroll", 6), "load": ("load", 0),
    "ALBUM": ("album", 0), "MUSIC": ("music", 0)
}
SIMPLE = {
    "mo1": {"movie": ("movie", 1), "bgm": ("bgm", 1), "vo": ("vo", 1),
            "mst": ("bgm_stop", 0), "eff": ("se", 1), "sst": ("se_stop", 0),
            "woff": ("se_stop", 0), "end": ("change", 1), "title_dsp": ("title_dsp", 0)},
    "mo2": {"MOV_PLY": ("movie", 1), "VO_STA": ("vo", 1), "TITLE": ("title", 1),
            "TITLE_DSP": ("title_dsp", 0)}
}


def require(condition, message):
    if not condition:
        raise Review(message)


def variable(name, mode):
    require(name not in {"FSEL", "FMONTH", "FDATE"}, "旧变量与目标引擎保留名冲突")
    return VARIABLES[mode].get(name, name)


def emit(command, *args):
    return "#" + command + (" " + ",".join(map(str, args)) if args else "")


def ticks(value, frequency):
    require(re.fullmatch(r"\d+(?:\.\d+)?", value), "等待时间无效")
    return round(float(value) * 1000 / frequency)



# Commands retained by the game authors but ignored by the Symbian parsers.
IGNORED = {
    "mo1": set((
        "mesx bg_eff set_savpnt clr_savpnt filt_in filt_out bg_uv_auto fade_out_stp "
        "OMAKE_OPEN_MD sub fade_in_stp bgm_stop "
    ).split()),
    "mo2": set((
        "SCRMODE FILT_IN SET_SAVPNT CLR_SAVPNT FILT_OUT ICON_SET EFF_SUN_HI_L_STA "
        "EFF_SUN_HI_R_STA EFF_SUN_YU_L_STA DIS_KEY OMAKE_OPEN EFF_SUN_STP VIB_STP CHR_COL "
        "VIB_QUAKE_L2_STA VIB_QUAKE_L3_STA BG_UV_MOVE VO_WAT DIS_SKIP EFF_RAIN_STP "
        "ENA_KEY ENA_SKIP RRND EFF_QUA_STA EFF_STP BGM_VOL SE_WAT EFF_COLLISION_L EFF_STA "
        "CHR_PRI BG_FLG BG_UV_AUTO BG_UV_SAVE LOGO_CHECK VIB_QUAKE_L1_STA "
        "EFF_SUN_YU_R_STA CHR_QUA BG_DSP2 CHR_ERSTC EFF_RAIN_L2_M_STA EFF_SUN_M1HI_R1_STA "
        "EFF_SUN_M1HI_L2_STA FADE_OUT_STA KEY_WAIT2 QUA FADE_OUT_WAT BG_DSPEX "
        "EFF_SNOW_STA EFF_SNOW_STP EFF_RAIN_L3_M_STA EFF_RAIN_L1_M_STA EFF_PAR CG_SCRL_BT "
        "VO_STP EFF_TRAIN VO_PLY SE_PLY "
    ).split()),
}


def sprite_position(token, width):
    if not token:
        return 50, 0
    m = re.fullmatch(r"CHR_(LEFT|CENTER|RIGHT)(_O)?([+-]\d+)?", token)
    require(m, "未知立绘位置 " + token)
    base, back, offset = m.groups()
    percent = {"LEFT": 25, "CENTER": 50, "RIGHT": 75}[base]
    return percent + round(int(offset or 0) * 100 / width), 0 if back else 1


def command_line(key, args, mode, titles, start, timed_se=None, width=320):
    one = mode == "mo1"
    if key in IGNORED[mode] or (one and key == "end" and not args):
        return []
    if key == ("csp" if one else "CHR_DSP"):
        require(len(args) >= 2 and args[0].isdigit() and args[1], "立绘缺少编号或图名")
        pos, layer = sprite_position(args[2] if len(args) > 2 else "", width)
        image = args[1][:6] if not one and len(args[1]) == 7 else args[1]
        return [emit("chara", args[0], image, pos, layer, 300)]
    if key == ("cspw" if one else "CHR_DSPW"):
        if one:
            require(len(args) >= 4, "双立绘缺少图名")
            first_id, second_id, first_image, second_image = args[:4]
            return [emit("chara", first_id, first_image, 25, 0, second_id, second_image, 75, 0, 300)]
        require(len(args) >= 3 and args[0] in ("0", "1"), "双立绘编号无效")
        left, ll = sprite_position((args[3] if len(args) > 3 else "") or "CHR_LEFT", width)
        right, rl = sprite_position((args[4] if len(args) > 4 else "") or "CHR_RIGHT", width)
        return [emit("chara",args[0],args[1][:6],left,ll,1-int(args[0]),args[2][:6],right,rl,300)]
    if key == ("cpos" if one else "CHR_POSC"):
        require(len(args) >= 2 and args[0].isdigit(), "立绘移动缺少参数")
        pos, _ = sprite_position(args[1], width)
        return [emit("chara_pos",args[0],pos,0,5)]
    simple = SIMPLE[mode].get(key, COMMON.get(key))
    if simple:
        target, arity = simple
        require(len(args) == arity and all(args), "参数数量或内容不符")
        return [emit(target, *args)]
    if key == ("wait" if one else "WAIT"):
        require(len(args) == 1, "等待需要一个参数")
        return [emit("wait", ticks(args[0], 60 if one else 70))]
    if key == ("set" if one else "RSET") or (not one and key in {"add", "sub"}):
        require(len(args) == 2 and re.fullmatch(r"[A-Za-z_]\w*", args[0])
                and re.fullmatch(r"(?:[A-Za-z_]\w*|\d+)", args[1]), "变量操作数待核对")
        return [emit(key.lower() if key in {"add", "sub"} else "set",
                     *(variable(a, mode) for a in args))]
    if one and key == "add":
        require(len(args) == 2 and re.fullmatch(r"-?\d+", args[1]), "MO1 加法需要整数增量")
        dest = variable(args[0], mode)
        # The target ignores a conditional whose right-hand variable is absent.
        return [emit("if", dest + "=" + dest, "add " + dest, args[1])]
    if key == "select_text":
        require(args and args[0].isdigit(), "文字菜单缺少选项数")
        size = int(args[0])
        require(size > 0 and len(args) == size + 8, "文字菜单参数数量不符")
        args = args.copy()
        color = args[-3]
        args[-3] = f"#{int(color) & 0xffffff:06X}" if color.isdigit() else "#FFFFFF"
        if args[-1] == "HINT_NONE":
            args.pop()
        return [emit("select_text", *args)]
    if key == "if":
        require(len(args) == 2 and re.fullmatch(r"goto\s+\S+", args[1]), "条件跳转格式待核对")
        m = re.fullmatch(r"(\w+)\s*(<>|!=|==|>=|<=|[=<>!])\s*(\w+)", args[0])
        require(m, "条件表达式待核对")
        left, op, right = m.groups()
        op = {"<>": "!=", "!": "!=", "==": "="}.get(op, op)
        return [emit("if", variable(left, mode) + op + variable(right, mode), args[1])]
    if key == ("scr_calen" if one else "SCR_CALEN"):
        require(len(args) == 1 and args[0], "日历缺少背景")
        return [emit("date", args[0], 60 if one else 70, 42, "#4080B1")]
    if one and key == "title":
        require(len(args) == 1 and args[0] in titles, "标题索引在 title_list.txt 中未找到")
        return [emit("title", titles[args[0]])]
    if key == "bgmonce":
        require(len(args) == 1 and args[0], "缺少曲目")
        return [emit("bgm", args[0], 0)]
    if one and key == "bg":
        require(len(args) >= 3 and args[0], "背景参数不完整")
        speed = args[2] if args[2].isdigit() else {"BG_SLOW": 500, "BG_VERYFAST": 10}.get(args[2], 250)
        return [emit("bg", args[0], args[1], speed)]
    if not one and key in {"BG_DSP", "CG_DSP", "BG_PART"}:
        require(args and args[0], "缺少背景")
        pos = []
        if key == "BG_PART":
            require(len(args) == 3 and all(re.fullmatch(r"-?\d+", n) for n in args[1:]), "背景坐标无效")
            pos = args[1:]
        return [emit("bg", args[0], "BG_ALPHA", 250, *pos)]
    if key in ({"fade_out", "fade_out_sta"} if one else {"FADE_OUT"}):
        require(args and args[0].isdigit(), "渐隐需要帧数")
        color = "#FFFFFF" if args[1:2] == ["FADE_WHITE"] else "#000000"
        return [emit("fade_out", color, int(args[0]) * 1000 // 60)]
    if key in ({"fade_in", "fade_in_sta"} if one else {"FADE_IN"}):
        duration = 300
        if key != "fade_in_sta" and args and args[0].isdigit():
            duration = int(args[0]) * 1000 // 60
        return [emit("fade_in", duration)]
    if not one and key in {"BGM_STA", "BGM_STP", "SE_STP", "VIB_COLLISION_L", "CHR_ERSW"}:
        if key == "BGM_STA":
            require(args and args[0], "缺少曲目")
            return [emit("bgm", args[0])]
        return [{"BGM_STP": "#bgm_stop", "SE_STP": "#se_stop",
                 "VIB_COLLISION_L": "#quake", "CHR_ERSW": "#chara_cls a,300"}[key]]
    if not one and key == "WIN_OFF":
        return ["#text_off"]
    if not one and key == "config":
        require(not args, "设置菜单参数无效")
        return ["#config"]
    if not one and key == "select_img":
        require(args and args[0].isdigit() and int(args[0]) > 0
                and len(args) == 3 + 3 * int(args[0]), "图片选项数量无效")
        require(args[1] and all(v.isdigit() for v in args[2:]), "图片选项变量或坐标待核对")
        require(all(v in ("0", "1") for v in args[4:-1:3]), "图片选项启用值待核对")
        return [emit("select_img", *args)]
    if not one and key == "FLUSH":
        require(len(args) in (1, 2), "闪屏参数数量无效")
        color = {"RED": "#FF0000", "BLUE": "#0000FF", "WHITE": "#FFFFFF"}.get(args[0], args[0])
        require(re.fullmatch(r"#[a-fA-F0-9]{6}", color), "未知闪屏颜色")
        duration = args[1] if len(args) == 2 else "300"
        require(duration.isdigit(), "闪屏时长无效")
        return [emit("flash", color, duration)]
    if not one and key == "SE_STA":
        if len(args) >= 2 and not args[1].isdigit():
            # The Symbian parser only calls SE_STA for numeric duration fields.
            return []
        if len(args) >= 2 and args[0] and args[1].isdigit() and timed_se:
            return [timed_se(args[0], int(args[1]))]
        require(len(args) == 1 and args[0], "限时音效需要单独核对")
        return [emit("se", args[0])]
    if not one and key == "GOTO_ENDING":
        require(len(args) <= 2, "结局跳转参数无效")
        return ["#wait 1000", "#fade_in 0", emit("change", args[1] if len(args) == 2 else start)]
    if not one and key == "CHR_DSPM":
        require(len(args) >= 4 and len(args) % 3 == 1 and args[-1].isdigit(), "立绘应为若干三元组及末尾的时长")
        result = []
        for index in range(0, len(args) - 1, 3):
            image, pos, layer = args[index:index + 3]
            require(all(re.fullmatch(r"-?\d+", n) for n in [pos, layer]), "立绘位置或图层无效")
            result.extend([index, image or "NULL", pos, layer])
        return [emit("chara", *result, int(args[-1]) * 17)]
    if key == ("crs" if one else "CHR_ERS"):
        require(len(args) >= 1 and args[0], "缺少立绘编号")
        return [emit("chara_cls", "a" if not one and args[0] == "3" else args[0], 300)]
    raise Review("尚无已验证的等价规则")


def dialogue(line, speaker, mode):
    line = re.sub(r"%[A-Za-z0-9]*", "", line)
    line = line.replace(r"\yf", "♪").replace(r"\.", "·").replace(r"\20", "　")
    if mode == "mo2":
        named = re.fullmatch(r"(.{1,9}?)(「[^」]*」|『[^』]*』)", line)
        speaker, line = named.groups() if named else ("", line)
    # Standard PyMO parses an ASCII comma as the next field, even inside text.
    line, speaker = line.replace(",", "，"), speaker.replace(",", "，")
    return emit("say", speaker, line) if speaker else emit("say", line)


def compile_script(content, mode, titles, start, timed_se=None, width=320):
    output, issues, counts, links = [], [], Counter(), []
    labels = set()
    lines = content.splitlines()
    speaker = ""
    cue_ms = 0
    index = 0
    while index < len(lines):
        line = lines[index].strip(" \t\ufeff")
        index += 1
        number = index
        key = "dialogue"
        try:
            if not line:
                continue
            if line.startswith(";"):
                if re.fullmatch(r";\t{1,2}RET\s*", line):
                    output.append("#ret")
                elif mode == "mo1" and line.startswith(";\tVIB_DOKA"):
                    output.append("#quake")
                elif mode == "mo1" and line.startswith(";\tSE_PLY"):
                    asset = line[8:].split(",")[0].strip()
                    require(asset, "特殊音效行缺少文件名")
                    output.append(emit("se", asset))
                continue
            if line.startswith("*"):
                speaker = ""
                if mode == "mo1" or line == "*":
                    continue
            if mode == "mo2" and line.startswith("@"):
                continue
            if not line.startswith("#"):
                if mode == "mo1" and line.startswith("【"):
                    require("】" in line, "人名缺少右括号")
                    speaker = line[1:line.index("】")]
                elif len(line) > 1:
                    output.append(dialogue(line, speaker, mode))
                continue
            parts = line[1:].split(None, 1)
            require(parts, "空指令")
            key = parts[0]
            args = [v.strip() for v in parts[1].split(",")] if len(parts) == 2 else []
            counts[key] += 1
            if key == ("sel" if mode == "mo1" else "SELECT"):
                require(len(args) in (1, 2) and args[0].isdigit(), "选项头无效")
                size = int(args[0])
                require(0 < size <= len(lines) - index, "选项数与剩余行数不符")
                options = [v.strip() for v in lines[index:index + size]]
                require(all(options), "存在空选项")
                output.append(emit("sel", size, *[a for a in args[1:] if a and a != "HINT_NONE"]))
                output.extend(options)
                index += size
                continue
            if key in ("bgm", "BGM_STA", "bgmonce"):
                cue_ms = 0
            if key in ("waittime", "bgtime", "csptime", "cspwtime"):
                require(args and args[-1].isdigit(), "音乐同步时间无效")
                cue = int(args[-1])
                if cue > cue_ms:
                    output.append(emit("wait", cue - cue_ms))
                cue_ms = max(cue, cue_ms)
                if key == "waittime":
                    continue
                if key == "bgtime":
                    output.append(emit("bg", args[0], "BG_ALPHA", 500))
                    cue_ms += 500
                    continue
                args = args[:-1]
                key = ("csp" if mode == "mo1" else "CHR_DSP") if key == "csptime" else "cspw"
                if key == "cspw" and mode == "mo2":
                    require(len(args) >= 4, "双立绘缺少图名")
                    first_id, second_id, first_image, second_image = args[:4]
                    output.append(emit("chara",first_id, first_image, 25, 0, second_id, second_image, 75, 0, 300))
                    cue_ms += 300
                    continue
            emitted = command_line(key, args, mode, titles, start, timed_se, width)
            for row in emitted:
                if row.startswith(("#chara ", "#wait ", "#fade_in ", "#fade_out ", "#chara_cls ")):
                    last = row.replace(" ", ",").split(",")[-1]
                    if last.isdigit():
                        cue_ms += int(last)
            output.extend(emitted)
            if key == "GOTO_ENDING":
                links.append((number, key, args[1] if len(args) == 2 else start))
            if key == "label":
                labels.add(args[0])
            if emitted and key in {"if", "goto", "change", "end", "EXT_CALL"}:
                target = args[1].split()[1] if key == "if" else args[0]
                links.append((number, key, target))
        except Review as exc:
            issues.append({"line": number, "command": key, "reason": str(exc)})
    return "\n".join(output) + "\n", issues, counts, labels, links
