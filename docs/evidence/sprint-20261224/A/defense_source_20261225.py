from pathlib import Path
from math import atan2, cos, sin
import os
import argparse
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor as color
from pypdf import PdfReader

from reportlab.pdfbase.cidfonts import UnicodeCIDFont
font_dir = Path(os.getenv('DATELOOP_FONT_DIR', 'C:/Windows/Fonts'))
parser = argparse.ArgumentParser()
parser.add_argument('--output', type=Path, default=Path('output/pdf/DateLoop_A_defense_20261225_updated.pdf'))
args = parser.parse_args()
if all((font_dir/f).is_file() for f in ('msyh.ttc','msyhbd.ttc')):
    for name, font in [('cn','msyh.ttc'),('bold','msyhbd.ttc')]:
        pdfmetrics.registerFont(TTFont(name, str(font_dir/font)))
else:
    pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
    # Use the CID CJK font where Microsoft Yahei is unavailable.


file = args.output
file.parent.mkdir(parents=True, exist_ok=True)
W, H = 960, 540
c = Canvas(str(file), pagesize=(W, H), pageCompression=1)
c.setTitle('DateLoop 课程答辩 | 识别闭环、验证集对照与实验边界')
c.setAuthor('DateLoop A')
navy, grey, teal, orange, light = '#162F43', '#425D71', '#006A63', '#AE4F22', '#E5F4F0'
base = 'https://github.com/DakerDack/dateloop/'
def txt(x, y, value, size=16, ink=navy, bold=False, center=False, link=None):
    font = ('bold' if bold else 'cn') if all((font_dir/f).is_file() for f in ('msyh.ttc','msyhbd.ttc')) else 'STSong-Light'
    width = pdfmetrics.stringWidth(value, font, size)
    left = x-width/2 if center else x
    assert left >= 0 and left + width < W-15, value
    c.setFillColor(color(ink))
    c.setFont(font, size)
    c.drawString(left, H-y, value)
    if link:
        c.linkURL(base+link, (left,H-y-4,left+width,H-y+size), relative=0, thickness=0)
    return left+width

def bar(x, y, w, h, ink):
    c.setFillColor(color(ink))
    c.rect(x, H-y-h, w, h, fill=1, stroke=0)

def arrow(x, y, u, v):
    c.setStrokeColor(color(teal))
    c.setLineWidth(2.1)
    c.line(x, H-y, u, H-v)
    direction = atan2(v-y, u-x)
    for a in (direction-0.48,direction+0.48):
        c.line(u,H-v,u-10*cos(a),H-v+10*sin(a))

def header(title,subtitle):
    bar(48, 32, 22, 4, teal)
    txt(80, 40, 'DateLoop    /    商品包装日期识别', 13, teal, True)
    txt(48, 89, title, 29, navy, True)
    txt(48, 125, subtitle, 16, grey)

def footer(page, sources):
    bar(48, 482, 864, 1, '#CEDEE3')
    x=48
    for value,link in sources:
        x=txt(x, 509, value, 12.5, teal, link=link)+23
    txt(870, 509, '%d / 3'%page, 13, grey)
    c.showPage()

header('识别结果如何回到标注环节', '设计闭环：一次纠错需可追溯至原图、预测快照和模型版本。')
for i, (title,line,small) in enumerate([
    ('上传包装照片','Gradio → FastAPI','保留原图和图像哈希'),
    ('定位并识别日期','YOLOv8n → PP-OCRv5','展示日期框、原文和解析值'),
    ('提交反馈','正确反馈计入统计','有误时选择错误类型并纠正'),
    ('注册和部署模型','固定验证集评估与准入','通过后可切换或回滚'),
    ('冻结数据版本','按组划分并核实许可','导出检测框与 OCR 标签'),
    ('人工修改标注','worker → Label Studio','复核日期框和原文')]):
    x=48+302*(i%3)
    y=154+142*(i//3)
    bar(x,y,260,105,light if i in (2,5) else '#F0F5F7')
    txt(x+130,y+30,title,18,teal if i in (2,5) else navy,True,True)
    txt(x+130,y+58,line,15,navy,False,True)
    txt(x+130,y+84,small,13,grey,False,True)
for x in [308,610]:
    arrow(x+6,206,x+35,206)
    arrow(x+35,349,x+6,349)
arrow(782,265,782,290)
arrow(178,290,178,265)
txt(48,435,'本机演示',16,teal,True)
txt(145,435,'正确反馈确认且不建 LS；错误反馈转 LS task 21，随后 V0→V1→V0。',15)
txt(145,462,'非法切换不改 active 指针；冷重启恢复 V0，实机预测非模拟。',14,grey)
footer(1,[('C 的连续演示回执','blob/099c6801ec6a39bcf8fab2c1a16293772bea1e00/docs/evidence/IT-65/composite_demo_receipt.json'),('C 的验收评论','issues/25#issuecomment-8036238417')])

header('同一验证集上的端到端识别对照','B 的统一评测使用固定 VAL 177 张图片、191 个日期区域；不使用封存测试集。')
for x,s in [(48,'模型'),(247,'正确识别的日期区域'),(672,'原文完全匹配'),(817,'整图正确')]:
    txt(x,165,s,14,grey,True)
for i,(label,regions,imgs,col) in enumerate([('V0 基线',164,140,grey),('V1 Active',169,143,teal),('V2',167,133,'#56798D'),('V3',166,135,'#56798D')]):
    y=203+43*i
    txt(48,y,label,18,col,True)
    bar(247,y-20,388,24,'#E5ECEF')
    bar(247,y-20,388*regions/191,24,col)
    txt(672,y,f'{regions}/191',15,navy,True)
    txt(817,y,f'{imgs}/177',15,navy,True)
    txt(247+388*regions/191-43,y-2,f'{regions/191:.2%}',13,'#FFFFFF',True,True)
txt(48,370,'V1 Active 在统一 VAL 两项端到端指标均最佳（169/191、143/177）；V2/V3 并非单调提升。',15,teal,True)
txt(48,406,'独立 OCR VAL：V2 183/191，V3 186/191（CER 分别 0.00543、0.00271）；不等同端到端。',15)
txt(48,446,'仅描述固定验证集表现，不证明增量样本的因果收益；V1 Active 已冻结为唯一最终候选。',14,orange,True)
footer(2,[('B 四代统一 VAL','issues/28#issuecomment-8035431031'),('B 独立 OCR VAL','issues/28#issuecomment-8033730232')])

header('A 组数据交付与最终评估边界','V2、V3 冻结与训练完成；A 已核对数据身份，最终锁定测试仍未运行。')
rows=[
('数据增量','V2 和 V3 各加入 4 个互斥训练组，来自已人工复核的 V1 Random 对照。','训练图由 V1 Active 的 1,421 张增至 1,425 和 1,429 张，固定验证集保持 177 张。'),
('真实反馈','API 和 UI 的两条纠正事件已审核，实际入训数为 0。','补齐原图、完整框、训练许可和分组证据后，再审核是否可用于训练。'),
('实验条件','冷启动子集 10/50 图、真人计时 24 图任务已备好，但无真实训练/计时结果。','C 的 ONNX 检测器单独更快，但体积变大、全链路变慢，不称压缩或整体提速。'),
('封存测试','锁定集 177 图/177 组，195 预期 GT 来自元数据和发布契约，A 未读取测试对象。','PR #32 合成 CI 通过；真实联调、依赖冻结和一次性审计仍待核验。仅条件批准一次开放。')]
for i,(head,a,b) in enumerate(rows):
    y=151+i*80
    bar(48,y,864,1,'#D8E3E8')
    txt(48,y+33,head,17,teal,True)
    txt(195,y+31,a,15,navy,True)
    txt(195,y+57,b,14,grey)
footer(3,[('V2 数据交接','issues/27#issuecomment-8029061216'),('V3 与冷启动','issues/27#issuecomment-8029129366'),('冻结数据交接','issues/28#issuecomment-8036053068'),('专用评估门禁','pull/32#issuecomment-8038933991')])
c.save()
reader=PdfReader(file)
assert len(reader.pages)==3
for idx,word in enumerate(['标注环节','169/191','1,429']):
    page=reader.pages[idx]
    assert word in page.extract_text()
    print(idx+1,len(page.get('/Annots',[])))
print(file.stat().st_size)


