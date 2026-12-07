"""生成合成演示文档：同一份维护手册的 PDF/DOCX、备件 XLSX、报警代码 CSV、示意图 PNG。

用法：在 knowledge-service 目录执行
    ../.venv/Scripts/python.exe -X utf8 scripts/make_demo_docs.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from pdfgen import Block, plain_blocks, write_pdf

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
SYN = DATA / "synthetic"
OUT = SYN / "docs"


def manual_text() -> str:
    return (SYN / "manual_ck6150.txt").read_text(encoding="utf-8")


def make_pdf() -> Path:
    path = OUT / "CK-6150_维护手册.pdf"
    blocks = plain_blocks(manual_text())
    write_pdf(
        str(path),
        blocks,
        "CK-6150 数控车床维护手册",
        meta={"author": "机维智链项目组", "subject": "合成维护手册", "creator": "maintgraph-ai pdfgen"},
    )
    return path


def make_docx() -> Path:
    from docx import Document
    from docx.shared import Pt

    path = OUT / "CK-6150_维护手册.docx"
    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(10.5)

    def add_heading(text: str, level: int) -> None:
        doc.add_heading(text, level=level)

    for raw in manual_text().splitlines():
        line = raw.strip()
        if not line:
            continue
        low = line.lower()
        if low.startswith("[page") and low.endswith("]"):
            doc.add_page_break()
            continue
        if line.startswith("#"):
            add_heading(line.lstrip("#").strip(), 1 if line.count("#") == 1 else 2)
            continue
        if (line.startswith("第") and ("章" in line[:6] or "节" in line[:6])):
            add_heading(line, 1)
            continue
        if line[:1].isdigit() and " " in line[:8]:
            add_heading(line, 2)
            continue
        doc.add_paragraph(line)
    doc.save(str(path))
    return path


def make_parts_xlsx() -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    path = OUT / "CK-6150_备件目录.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "备件目录"
    headers = ["备件编码", "名称", "规格型号", "适配部位", "参考库存", "建议更换周期", "备注"]
    rows = [
        ["SP-7014C", "角接触球轴承", "7014C P4 成对", "主轴前轴承", "2 套", "6000 h 或振动超标时", "加热至 80 摄氏度压装，禁止明火"],
        ["SP-6206", "深沟球轴承", "6206-2RS", "后轴承", "2 套", "6000 h", "与主轴同拆装"],
        ["SP-BELT-B", "B 型传动皮带", "B-1800", "主轴传动", "6 根", "2000 h 或打滑报警", "三根同时更换"],
        ["SP-LG2", "合成润滑脂", "LG-2 45g", "主轴润滑单元", "10 支", "2000 h", "加注前清洁注脂口"],
        ["SP-SEAL-01", "主轴端盖密封圈", "O 形圈 85x3", "主轴端盖", "4 件", "每次拆装更换", "禁止使用旧件"],
        ["SP-SENSOR-T", "温度传感器", "PT100 A 级", "前轴承座测温", "1 件", "按计量检定周期", "测点固定于水平方向"],
    ]
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append(row)
    widths = [14, 14, 16, 14, 10, 22, 30]
    for idx, width in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + idx)].width = width
    ws2 = wb.create_sheet("保养周期")
    ws2.append(["项目", "周期", "标准", "责任人"])
    for row in [
        ["润滑脂检查", "500 h", "变色/结块即更换", "保养班组"],
        ["润滑脂更换", "2000 h", "LG-2，每侧 45 g", "保养班组"],
        ["皮带张力检查", "1000 h", "下垂量 1.5-2.0 mm（跨距中点 50 N）", "保养班组"],
        ["主轴径向跳动", "3000 h 或大修后", "≤0.005 mm", "设备工程师"],
        ["振动速度有效值", "每月", "≤4.5 mm/s", "点检员"],
    ]:
        ws2.append(row)
    wb.save(str(path))
    return path


def make_alarm_csv() -> Path:
    path = OUT / "CK-6150_报警代码表.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["报警代码", "报警含义", "可能原因", "处置建议", "安全等级"])
        for row in [
            ["ALM-21", "主轴振动超限", "轴承磨损、预紧过大、地脚松动", "停机检查前轴承与同轴度，复测振动", "停机检修"],
            ["ALM-22", "主轴温升超限", "润滑脂不足或变质、冷却不畅", "补充/更换 LG-2 润滑脂，复测温升", "降速观察"],
            ["ALM-31", "皮带打滑", "张力不足、皮带磨损、带轮偏磨", "调整张力至下垂量合格，磨损则更换", "停机调整"],
            ["ALM-32", "调速器过载", "负载突增、参数设置错误", "检查切削参数与主轴负载记录", "排查复位"],
            ["ALM-41", "冷却液不足", "液位低、管路堵塞", "补液并清理过滤器", "可继续短时运行"],
            ["ALM-42", "主轴定位偏差", "编码器松动、同步带打滑", "检查编码器与同步带，重新回零", "停机检修"],
        ]:
            writer.writerow(row)
    return path


def make_diagram_png() -> Path:
    from PIL import Image, ImageDraw

    path = OUT / "主轴温升趋势示意.png"
    img = Image.new("RGB", (960, 540), (248, 249, 251))
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, 920, 500], outline=(180, 190, 205), width=2)
    draw.line([80, 460, 880, 460], fill=(120, 130, 140), width=2)
    draw.line([80, 460, 80, 80], fill=(120, 130, 140), width=2)
    points = [(80, 460), (200, 380), (320, 330), (440, 390), (560, 300), (680, 250), (800, 290)]
    draw.line(points, fill=(200, 60, 60), width=4)
    for x, y in points[1:]:
        draw.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(200, 60, 60))
    caption = "图：主轴前轴承座温升趋势（合成示意），升温超过 25 K 触发 ALM-22 需检查润滑脂 LG-2 并复测。"
    draw.text((80, 60), "主轴温升趋势（合成示意）", fill=(30, 40, 60))
    draw.text((80, 490), caption, fill=(60, 70, 90))
    img.save(str(path), pnginfo=None)
    # 写 PNG tEXt 块，便于解析器提取图注
    from PIL.PngImagePlugin import PngInfo
    info = PngInfo()
    info.add_itxt("Description", caption)
    info.add_itxt("Title", "主轴温升趋势示意")
    img.save(str(path), pnginfo=info)
    return path


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    made = {
        "pdf": str(make_pdf()),
        "docx": str(make_docx()),
        "xlsx": str(make_parts_xlsx()),
        "csv": str(make_alarm_csv()),
        "png": str(make_diagram_png()),
    }
    print(json.dumps(made, ensure_ascii=False, indent=2))
    for key, path in made.items():
        p = Path(path)
        print(f"{key}: {p.stat().st_size} bytes -> {p}")


if __name__ == "__main__":
    main()
