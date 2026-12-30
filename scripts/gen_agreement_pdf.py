"""生成《校园墙用户协议》PDF 到 public/agreement.pdf。

用法：python scripts/gen_agreement_pdf.py
依赖：reportlab（pip install reportlab）；中文字体使用 Windows 自带微软雅黑。
"""
import os

from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE_DIR, 'public', 'agreement.pdf')

FONT_DIR = os.path.join(os.environ.get('WINDIR', r'C:\Windows'), 'Fonts')
REG = os.path.join(FONT_DIR, 'msyh.ttc')
BOLD = os.path.join(FONT_DIR, 'msyhbd.ttc')

pdfmetrics.registerFont(TTFont('YaHei', REG, subfontIndex=0))
pdfmetrics.registerFont(TTFont('YaHei-Bold', BOLD if os.path.exists(BOLD) else REG, subfontIndex=0))

TITLE = ParagraphStyle('title', fontName='YaHei-Bold', fontSize=20, leading=28,
                       alignment=TA_CENTER, spaceAfter=6)
META = ParagraphStyle('meta', fontName='YaHei', fontSize=10.5, leading=16,
                      alignment=TA_CENTER, textColor='#6b7280', spaceAfter=18)
H1 = ParagraphStyle('h1', fontName='YaHei-Bold', fontSize=13, leading=22,
                    spaceBefore=12, spaceAfter=4)
BODY = ParagraphStyle('body', fontName='YaHei', fontSize=10.5, leading=19,
                      alignment=TA_JUSTIFY, firstLineIndent=21, spaceAfter=2)
NOTE = ParagraphStyle('note', fontName='YaHei', fontSize=10.5, leading=19,
                      alignment=TA_JUSTIFY, firstLineIndent=21,
                      textColor='#374151', spaceBefore=10)

CONTENT = [
    ('h1', '一、服务说明'),
    ('p', '本服务是面向校园用户的匿名留言墙，提供匿名投稿、评论与举报功能。本服务不要求实名注册，投稿内容默认以匿名形式展示。'),
    ('h1', '二、匿名投稿规则'),
    ('p', '1. 你应对所发布内容的真实性、合法性负责。'),
    ('p', '2. 禁止利用匿名功能发布违法违规、侵犯他人合法权益的信息。'),
    ('p', '3. 同一网络地址（IP）存在投稿频率限制，请勿刷屏或恶意占用资源。'),
    ('p', '4. 管理员有权对违规内容进行隐藏、删除，并对违规网络地址采取限制措施。'),
    ('h1', '三、禁止发布的内容'),
    ('p', '你不得发布含有下列内容的信息：'),
    ('p', '1. 违反国家法律法规的内容；'),
    ('p', '2. 侮辱、诽谤、威胁、骚扰他人，或泄露他人隐私（姓名、学号、联系方式、住址、照片等）；'),
    ('p', '3. 色情、暴力、血腥、赌博、毒品等不良信息；'),
    ('p', '4. 商业广告、刷单、诈骗、传销及导流信息；'),
    ('p', '5. 侵犯他人知识产权的内容；'),
    ('p', '6. 其他违反公序良俗或干扰本服务正常运营的内容。'),
    ('h1', '四、评论规范'),
    ('p', '评论同样适用本协议关于内容规范的全部约定。你应对自己发表的评论负责。'),
    ('h1', '五、举报与处理'),
    ('p', '你可以对违规内容进行举报。管理员将根据举报进行核实，并有权对违规内容作出隐藏、删除等处理。'),
    ('h1', '六、IP 记录与隐私'),
    ('p', '1. 为保障服务安全与内容治理，本服务会记录投稿、评论、举报时的网络地址（IP），用于频率限制、违规追溯与封禁。'),
    ('p', '2. 匿名投稿不会在页面公开展示你的身份信息；网络地址仅在管理后台以打码形式供管理员用于治理。'),
    ('p', '3. 请勿在投稿内容中主动填写个人敏感信息。'),
    ('h1', '七、知识产权'),
    ('p', '你保证对发布内容拥有合法权利。你授予本服务在运营范围内展示、存储该内容的非独占许可。'),
    ('h1', '八、免责声明'),
    ('p', '1. 用户发布的内容仅代表其个人观点，不代表本服务立场。'),
    ('p', '2. 因用户违反本协议或法律法规产生的责任由用户自行承担。'),
    ('p', '3. 本服务有权在必要时中断或调整服务，因不可抗力或系统维护造成的影响，本服务不承担责任。'),
    ('h1', '九、协议变更'),
    ('p', '本服务可根据运营需要修订本协议，修订后在本页面公布。你继续使用本服务即视为接受修订后的协议。'),
    ('h1', '十、其他'),
    ('p', '本协议的解释权归本服务运营方所有。如你对本协议有异议，请停止使用本服务。'),
]


def build():
    doc = SimpleDocTemplate(
        OUT, pagesize=A4,
        leftMargin=22 * mm, rightMargin=22 * mm,
        topMargin=20 * mm, bottomMargin=20 * mm,
        title='校园墙用户协议', author='校园墙',
    )
    story = [
        Paragraph('校园墙用户协议', TITLE),
        Paragraph('生效日期：2026-12-30', META),
        Paragraph('欢迎使用校园墙（以下简称“本服务”）。在匿名投稿前，请你完整阅读本协议。'
                  '你点击“同意”并成功投稿，即表示你已阅读、理解并接受本协议全部条款。', BODY),
    ]
    for kind, text in CONTENT:
        story.append(Paragraph(text, H1 if kind == 'h1' else BODY))
    story.append(Spacer(1, 10))
    story.append(Paragraph('（本协议全文完）', NOTE))
    doc.build(story)
    print('generated:', OUT, os.path.getsize(OUT), 'bytes')


if __name__ == '__main__':
    build()
