from pathlib import Path
from math import atan2, cos, sin, comb
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.lib.colors import HexColor as color
from pypdf import PdfReader

for name, font in [('cn', 'msyh.ttc'), ('bold', 'msyhbd.ttc')]:
    pdfmetrics.registerFont(TTFont(name, 'C:/Windows/Fonts/' + font))

file = Path('output/pdf/DateLoop_A_defense_20261224_reviewed.pdf')
W, H = 960, 540
c = Canvas(str(file), pagesize=(W, H), pageCompression=1)
c.setTitle('DateLoop 课程答辩 | 识别闭环、验证集对照与实验边界')
c.setAuthor('DateLoop A')
navy, grey, teal, orange, light = '#162F43', '#425D71', '#006A63', '#AE4F22', '#E5F4F0'
base = 'https://github.com/DakerDack/dateloop/'
def txt(x, y, value, size=16, ink=navy, bold=False, center=False, link=None):
    font = 'bold' if bold else 'cn'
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
txt(145,435,'V0 漏读首位 0，纠错后任务 19 完成人工复核。随后切换 V1，再回滚到 V0。',15)
txt(145,462,'此轮未验证正确反馈或冷重启；使用既有模型，纠错并不等于入训。',14,grey)
footer(1,[('C 的连续演示回执','blob/main/docs/evidence/IT-64/continuous_demo_receipt.json'),('原始反馈记录','blob/main/docs/handoff/v1-active/C_feedback_loop_20261208.json')])

header('同一验证集上的端到端识别对照','B 的统一评测使用 177 张图片、191 个日期区域。两组 V1 各新增 8 张训练图。')
for x,s in [(48,'模型'),(247,'正确识别的日期区域'),(672,'原文完全匹配'),(817,'整图正确')]:
    txt(x,165,s,14,grey,True)
for i,(label,regions,imgs,col) in enumerate([('V0 基线',164,140,grey),('V1 Active',169,143,teal),('V1 Random',159,137,'#56798D')]):
    y=207+59*i
    txt(48,y,label,18,col,True)
    bar(247,y-20,388,24,'#E5ECEF')
    bar(247,y-20,388*regions/191,24,col)
    txt(672,y,f'{regions}/191',15,navy,True)
    txt(817,y,f'{imgs}/177',15,navy,True)
    txt(247+388*regions/191-43,y-2,f'{regions/191:.2%}',13,'#FFFFFF',True,True)
txt(48,370,'Active 比基线多识别 5 个区域（+2.62 个百分点），比随机组多识别 10 个（+5.24 个百分点）。',15,teal,True)
txt(48,406,'与基线逐图配对，Active 修复 13 张，退化 10 张。与随机组配对，修复 12 张，退化 6 张。',15)
p=[2*sum(comb(a+b,j) for j in range(min(a,b)+1))/2**(a+b) for a,b in [(13,10),(12,6)]]
txt(48,446,f'小样本探索性比较。整图配对的双侧精确 McNemar 检验 p = {p[0]:.6f}、{p[1]:.6f}，差异均未达显著。',14,orange,True)
footer(2,[('B 的验证集逐图配对','issues/28#issuecomment-8030094278'),('对照设计与统计口径','issues/25')])

header('哪些证据可以支持下一轮训练','V2、V3 数据已冻结，B 已核验并组装；模型训练与验证结果待实测。')
rows=[
('数据增量','V2 和 V3 各加入 4 个互斥训练组，来自已人工复核的 V1 Random 对照。','训练图由 V1 Active 的 1,421 张增至 1,425 和 1,429 张，固定验证集保持 177 张。'),
('真实反馈','API 和 UI 的两条纠正事件已审核，实际入训数为 0。','补齐原图、完整框、训练许可和分组证据后，再审核是否可用于训练。'),
('实验条件','冷启动子集为 10 张和 50 张。预标注效率试验已备好 24 张训练图。','计时需要两名未见过这批图的标注员和一名独立复核员，目前没有真人计时结果。'),
('模型选择','C 的 ONNX 检测器单独推理更快，但模型目录增大，含 OCR 的全链路耗时也增加。','在验证集上冻结候选模型、阈值和协议后，由 B 对锁定测试集执行一次正式评估。')]
for i,(head,a,b) in enumerate(rows):
    y=151+i*80
    bar(48,y,864,1,'#D8E3E8')
    txt(48,y+33,head,17,teal,True)
    txt(195,y+31,a,15,navy,True)
    txt(195,y+57,b,14,grey)
footer(3,[('V2 数据交接','issues/27#issuecomment-8029061216'),('V3 与冷启动','issues/27#issuecomment-8029129366'),('B 组装回执','issues/28#issuecomment-8031200131'),('C 的实机对比','blob/main/docs/evidence/IT-64/README.md'),('最终评测协议','issues/26')])
c.save()
reader=PdfReader(file)
assert len(reader.pages)==3
for idx,word in enumerate(['标注环节','0.677639','1,429']):
    page=reader.pages[idx]
    assert word in page.extract_text()
    print(idx+1,len(page.get('/Annots',[])))
print(file.stat().st_size)


