#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
JD简历定制工具 - 完整独立版 v2
功能：
1. 拖拽简历文件
2. 解析JD提取邮箱、邮件主题、简历命名格式
3. 使用Kimi AI根据JD定制招聘信内容
4. 固定格式招聘信模板
5. 发送前可编辑招聘信
6. 按JD命名格式重命名简历
7. 发送邮件（附件=简历，正文=招聘信）
"""

import sys
import os

# 加载.env文件
def load_env_file():
    """从.env文件加载环境变量"""
    env_paths = [
        os.path.join(os.path.dirname(__file__), '.env'),
        os.path.join(os.getcwd(), '.env'),
    ]
    for env_path in env_paths:
        if os.path.exists(env_path):
            with open(env_path, 'r', encoding='utf-8') as f:
                for line in f:
                    line = line.strip()
                    if line and not line.startswith('#') and '=' in line:
                        key, value = line.split('=', 1)
                        os.environ.setdefault(key, value)
            break

load_env_file()

# 设置Qt插件路径
if sys.platform == 'win32':
    qt_paths = [
        os.path.join(sys.prefix, 'Lib', 'site-packages', 'PyQt5', 'Qt5', 'plugins'),
        os.path.join(sys.prefix, 'Lib', 'site-packages', 'PyQt5', 'Qt', 'plugins'),
    ]
    for path in qt_paths:
        if os.path.exists(path):
            os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = path
            break

import re
import yaml
import smtplib
import ssl
import requests
from datetime import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email.header import Header
from email import encoders
from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional

from PyQt5.QtWidgets import (QApplication, QDialog, QVBoxLayout, QHBoxLayout, QLabel,
                             QPushButton, QTextEdit, QLineEdit, QFileDialog,
                             QProgressBar, QMessageBox, QGroupBox, QFormLayout,
                             QCheckBox, QDialogButtonBox, QStackedWidget, QScrollArea,
                             QWidget)
from PyQt5.QtCore import Qt, QThread, pyqtSignal


# ==================== 招聘信模板（正式格式，带首行缩进） ====================

COVER_LETTER_TEMPLATE = """尊敬的招聘老师：
　　您好！
　　我叫{applicant_name}，{education_info}，{work_mode}实习，可{arrival_time}到岗，可实习{internship_duration}，每周{work_days}，联系电话：{phone}。在此，我想向您介绍自己，希望能获得这份宝贵的实习机会。
　　{company_attraction}
　　{personal_match}
　　{skills_experience}
　　综上所述，相信我的{summary_skills}，能为团队注入价值。感谢您抽出宝贵时间阅读我的求职信，期待能有机会与您进一步交流，向您当面展现我适配贵公司的能力与热情！
顺颂商祺
{applicant_name}
电话：{phone}
邮箱：{email}
{date}
"""


# ==================== 数据模型 ====================

@dataclass
class JDInfo:
    """JD信息"""
    company_name: str = ""
    position_name: str = ""
    email: str = ""
    email_subject: str = ""
    resume_naming: str = ""
    skills: List[str] = field(default_factory=list)
    requirements: List[str] = field(default_factory=list)
    raw_text: str = ""


@dataclass
class WorkflowResult:
    """工作流结果"""
    success: bool
    message: str
    resume_path: str = ""
    cover_letter: str = ""
    email_sent: bool = False
    email_recipient: str = ""
    email_subject: str = ""
    match_score: float = 0.0
    steps_completed: List[str] = field(default_factory=list)
    errors: List[str] = field(default_factory=list)


@dataclass
class BasicInfo:
    """用户基本信息"""
    name: str = ""                          # 姓名
    phone: str = ""                        # 手机号
    email: str = ""                        # 邮箱
    school: str = ""                       # 学校
    major: str = ""                        # 专业
    education: str = ""                    # 学历（本科/硕士/博士）
    grade: str = ""                        # 年级（大三/研一等）
    internship_duration: str = ""          # 实习时长（如：3个月、6个月）
    arrival_time: str = ""                 # 到岗时间（如：随时、一周后）
    work_mode: str = ""                    # 工作模式（线上/线下/混合）
    work_days_per_week: str = ""           # 每周工作天数
    city: str = ""                         # 所在城市/期望城市
    personal_advantages: str = ""          # 个人优势简述

    def to_dict(self) -> dict:
        """转换为字典"""
        return {
            'name': self.name,
            'phone': self.phone,
            'email': self.email,
            'school': self.school,
            'major': self.major,
            'education': self.education,
            'grade': self.grade,
            'internship_duration': self.internship_duration,
            'arrival_time': self.arrival_time,
            'work_mode': self.work_mode,
            'work_days_per_week': self.work_days_per_week,
            'city': self.city,
            'personal_advantages': self.personal_advantages,
        }

    @classmethod
    def from_dict(cls, data: dict) -> 'BasicInfo':
        """从字典创建"""
        return cls(
            name=data.get('name', ''),
            phone=data.get('phone', ''),
            email=data.get('email', ''),
            school=data.get('school', ''),
            major=data.get('major', ''),
            education=data.get('education', ''),
            grade=data.get('grade', ''),
            internship_duration=data.get('internship_duration', ''),
            arrival_time=data.get('arrival_time', ''),
            work_mode=data.get('work_mode', ''),
            work_days_per_week=data.get('work_days_per_week', ''),
            city=data.get('city', ''),
            personal_advantages=data.get('personal_advantages', ''),
        )


# ==================== 配置管理 ====================

class ConfigManager:
    """配置管理器 - 保存和加载用户基本信息"""

    CONFIG_FILE = 'user_config.yaml'

    @classmethod
    def load_basic_info(cls) -> BasicInfo:
        """加载基本信息"""
        config_path = os.path.join(os.path.dirname(__file__), cls.CONFIG_FILE)
        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    data = yaml.safe_load(f)
                    if data and 'basic_info' in data:
                        return BasicInfo.from_dict(data['basic_info'])
            except Exception as e:
                print(f"加载配置失败: {e}")
        return BasicInfo()

    @classmethod
    def save_basic_info(cls, info: BasicInfo) -> bool:
        """保存基本信息"""
        config_path = os.path.join(os.path.dirname(__file__), cls.CONFIG_FILE)
        try:
            # 读取现有配置
            data = {}
            if os.path.exists(config_path):
                with open(config_path, 'r', encoding='utf-8') as f:
                    data = yaml.safe_load(f) or {}

            # 更新基本信息
            data['basic_info'] = info.to_dict()

            # 保存
            with open(config_path, 'w', encoding='utf-8') as f:
                yaml.dump(data, f, allow_unicode=True, sort_keys=False)
            return True
        except Exception as e:
            print(f"保存配置失败: {e}")
            return False


# ==================== Kimi AI客户端 ====================

class KimiClient:
    """Kimi AI客户端"""

    def __init__(self):
        # 从环境变量或配置文件获取API密钥
        api_key = os.getenv('KIMI_API_KEY', '')
        self.api_key = api_key
        # 使用Kimi官方API端点
        self.api_base = 'https://api.moonshot.cn/v1'
        self.model = 'kimi-k2-072515'
        self.available = bool(self.api_key)

    def generate_text(self, prompt: str) -> Optional[str]:
        """生成文本"""
        if not self.available:
            return None

        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {self.api_key}'
        }

        data = {
            'model': self.model,
            'messages': [{'role': 'user', 'content': prompt}],
            'temperature': 0.7,
            'max_tokens': 2000,
            'stream': False
        }

        try:
            response = requests.post(
                f"{self.api_base}/chat/completions",
                headers=headers, json=data, timeout=60
            )
            response.raise_for_status()
            result = response.json()

            if 'choices' in result and len(result['choices']) > 0:
                return result['choices'][0]['message']['content']
        except Exception as e:
            print(f"Kimi API错误: {e}")

        return None

    def generate_cover_letter_content(self, jd_text: str, company_name: str,
                                     position_name: str, applicant_name: str,
                                     basic_info: 'BasicInfo' = None,
                                     resume_content: str = "") -> Dict[str, str]:
        """使用Kimi AI生成招聘信各段落内容 - 高度个性化，融合JD和简历"""

        # 构建个人信息上下文
        personal_context = ""
        if basic_info:
            personal_context = f"""
申请人背景：
- 姓名：{basic_info.name}
- 学校：{basic_info.school} {basic_info.education} {basic_info.grade}
- 专业：{basic_info.major}
- 可实习时长：{basic_info.internship_duration or '未说明'}
- 可到岗时间：{basic_info.arrival_time or '未说明'}
- 工作模式：{basic_info.work_mode or '未说明'}
- 每周可工作：{basic_info.work_days_per_week or '未说明'}
- 个人优势：{basic_info.personal_advantages or '未说明'}
"""

        # 构建简历内容上下文
        resume_context = ""
        if resume_content:
            resume_context = f"""
简历内容摘要：
{resume_content[:2000]}
"""

        # 生成公司吸引力段落 - 结合JD具体业务
        # 生成公司吸引力段落 - 概括个人经历与职位的契合度
        company_prompt = f"""根据以下JD、申请人背景和简历内容，写一段概括性的介绍，说明个人经历与该职位的契合度。要求：
1. 用正式、专业的语气，开头直接说"个人经历涉及..."
2. 从简历中提取2-3个与JD最相关的关键领域/能力（如数据分析、行业研究、战略规划等）
3. 1-2句话，简洁有力
4. 必须结合简历中的具体经历，不要泛泛而谈

公司名称：{company_name}
职位：{position_name}
JD内容：
{jd_text[:1500]}
{personal_context}
{resume_context}

只输出段落内容，不要标题。示例："个人经历涉及数据挖掘、市场研究、商业分析等多个领域，与该职位的要求高度契合。"""

        # 生成学术/实践经历段落 - 详细描述学术和实践经历
        match_prompt = f"""根据以下JD、申请人背景和简历内容，写一段详细的学术和实践经历介绍。要求：
1. 用正式、专业的语气，分层次描述
2. 第一部分：学术层面（学校、专业、核心课程、学术竞赛等）
3. 第二部分：实践经历（从简历中提取最相关的2-3个项目/实习经历，具体描述）
4. 必须从简历中提取具体经历，用简历中的项目名称、公司名称、具体工作内容
5. 每部分3-4句话，具体且有数据支撑
6. 使用专业的商业/学术词汇

职位：{position_name}
JD要求：
{jd_text[:1500]}
{personal_context}
{resume_context}

只输出段落内容，不要标题。示例格式：
"在学术层面，我于[学校][专业]构建了扎实的知识体系，核心课程涵盖[课程1]、[课程2]及[课程3]等。学术实践中，我[具体成就]，这段经历不仅锤炼了我的[能力1]与[能力2]，更深化了对[领域]的认知。
实践经历中，在[项目/行业]研究中，我[具体工作]，系统掌握了从[技能1]到[技能2]的工作逻辑。此外，我通过[其他项目]沉淀核心能力，强化了[专业能力]。"""

        # 生成校园实践和技能段落
        skills_prompt = f"""根据以下JD、申请人背景和简历内容，写一段校园实践和技能介绍。要求：
1. 用正式、专业的语气
2. 第一部分：校园实践（从简历中提取社团、学生工作、组织活动经历）
3. 第二部分：专业技能（从简历中提取软件工具、语言能力、技术技能等）
4. 必须从简历中提取具体内容，不要编造
5. 每部分2-3句话，具体且有说服力
6. 体现综合素质和团队协作能力

职位：{position_name}
JD要求：
{jd_text[:1500]}
{personal_context}
{resume_context}

只输出段落内容，不要标题。示例格式：
"校园实践方面，我通过多维角色提升综合素养：担任[职务]期间，[具体工作]，磨练了[能力1]与[能力2]；作为[项目/社团]成员，负责[具体工作]。
技能上，我精通[工具1]、[工具2]及[工具3]等工具，具备[专业技能1]和[专业技能2]。"""

        # 生成总结技能关键词
        summary_prompt = f"""根据以下JD、申请人背景和简历内容，总结3-4个核心能力关键词。要求：
1. 简洁的短语形式，用顿号分隔
2. 必须从简历中提取最突出的能力
3. 与JD要求高度相关
4. 体现申请人的核心竞争力

JD要求：
{jd_text[:800]}
{personal_context}
{resume_context}

只输出关键词短语，不要其他内容。示例："金融分析视角、行业研究能力、数据挖掘技能、项目协作经验"""

        company_attraction = self.generate_text(company_prompt) or f"个人经历涉及数据分析、市场研究等多个领域，与{position_name}的要求高度契合。"
        personal_match = self.generate_text(match_prompt) or f"在学术层面，我构建了扎实的知识体系。在实践中，我参与了多个项目，积累了丰富的实战经验。"
        skills_experience = self.generate_text(skills_prompt) or f"校园实践方面，我通过多维角色提升综合素养。技能上，我精通Office套件，具备良好的数据分析能力。"
        summary_skills = self.generate_text(summary_prompt) or "专业知识、实践经验和协作能力"

        return {
            'company_attraction': company_attraction,
            'personal_match': personal_match,
            'skills_experience': skills_experience,
            'summary_skills': summary_skills
        }


# ==================== JD解析器 ====================

class JDParser:
    """JD解析器"""

    def parse(self, jd_text: str) -> JDInfo:
        """解析JD文本"""
        info = JDInfo(raw_text=jd_text)

        # 提取邮箱
        patterns = [
            r'[\w\.-]+@[\w\.-]+\.\w+',
            r'(?:邮箱|发送至|投递至|发至|请发至)[:：]?\s*([\w\.-]+@[\w\.-]+\.\w+)',
        ]
        for pattern in patterns:
            match = re.search(pattern, jd_text, re.IGNORECASE)
            if match:
                email = match.group(1) if match.groups() else match.group(0)
                info.email = email.strip()
                break

        # 提取公司名称
        company_patterns = [
            r'^\s*([^\n]+?)(?:招聘|诚聘|急聘)',
            r'公司[:：]?\s*([^\n]+)',
        ]
        for pattern in company_patterns:
            match = re.search(pattern, jd_text, re.MULTILINE)
            if match:
                info.company_name = match.group(1).strip() if match.groups() else match.group(0).strip()
                break

        # 提取职位名称（改进版，避免匹配到职责描述）
        # 首先尝试匹配JD开头的职位标题（很多JD直接把职位名放第一行）
        first_lines = jd_text.strip().split('\n')[:3]  # 看前3行
        for line in first_lines:
            line = line.strip()
            # 如果一行看起来像职位名称（包含"实习"、"工程师"、"运营"等关键词，且不包含不良关键词）
            if line and len(line) < 50:
                job_keywords = ['实习', '工程师', '运营', '产品', '开发', '设计', '市场', '销售', '助理', '专员', '经理', '主管']
                bad_keywords = ['职责', '工作', '要求', '负责', '任职', '描述', '内容', '我们', '公司', '邮箱', '投递']
                if any(kw in line for kw in job_keywords) and not any(bad in line for bad in bad_keywords):
                    # 移除常见的后缀
                    clean_line = re.sub(r'[（(].*?[）)]', '', line)  # 移除括号内容
                    clean_line = clean_line.strip()
                    if clean_line and len(clean_line) > 3:
                        info.position_name = clean_line
                        break

        # 如果没找到，使用正则表达式匹配
        if not info.position_name:
            position_patterns = [
                # 优先匹配明确的职位标题格式
                r'(?:招聘|诚聘|急聘)[\s]*[:：]?\s*["\']?([^"\'\n]{2,50})["\']?(?:\n|$|,)',
                r'(?:职位|岗位)[\s]*[:：]\s*["\']?([^"\'\n]{2,50})["\']?',
                r'(?:职位名称|岗位名称)[\s]*[:：]\s*["\']?([^"\'\n]{2,50})["\']?',
                # 匹配"招XX"格式
                r'招[聘]*[\s]*[:：]?\s*([^\n]{2,50})(?:\n|$|,)',
            ]

            for pattern in position_patterns:
                match = re.search(pattern, jd_text, re.MULTILINE | re.IGNORECASE)
                if match:
                    position = match.group(1).strip()
                    # 过滤掉明显错误的匹配
                    bad_keywords = ['职责', '工作', '要求', '负责', '任职', '描述', '内容', '我们', '公司']
                    if position and len(position) > 2:
                        if not any(kw in position for kw in bad_keywords):
                            info.position_name = position
                            break
                        else:
                            # 如果包含错误关键词，继续查找
                            continue

        # 提取邮件主题格式（更全面的模式，使用单词边界避免匹配"职责"等词）
        subject_patterns = [
            r'(?:邮件)?主题[\s]*[:：]\s*["\']?([^"\'\n]+)["\']?',
            r'主题格式[\s]*[:：]\s*["\']?([^"\'\n]+)["\']?',
            r'标题格式[\s]*[:：]\s*["\']?([^"\'\n]+)["\']?',
            r'邮件标题[\s]*[:：]\s*["\']?([^"\'\n]+)["\']?',
            r'邮件名[\s]*[:：]\s*["\']?([^"\'\n]+)["\']?',
            r'Subject[\s]*[:：]\s*["\']?([^"\'\n]+)["\']?',
            r'邮件主题[\s]+([^"\'\n]{5,50})',  # 匹配"邮件主题 内容"格式（无冒号）
        ]
        for pattern in subject_patterns:
            match = re.search(pattern, jd_text, re.IGNORECASE)
            if match:
                info.email_subject = match.group(1).strip()
                # 移除可能的引号
                info.email_subject = info.email_subject.strip('"\'')
                # 过滤掉明显错误的匹配（如"职责"、"工作内容"等）
                if info.email_subject and len(info.email_subject) > 3:
                    # 检查是否包含职位相关关键词
                    bad_keywords = ['职责', '工作', '要求', '负责', '任职', '岗位描述']
                    if not any(kw in info.email_subject for kw in bad_keywords):
                        break
                    else:
                        # 如果是错误匹配，继续查找下一个
                        info.email_subject = ""
                        continue

        # 提取简历命名格式
        naming_patterns = [
            r'(?:简历)?命名[:：]?\s*([^\n]+)',
            r'文件名[:：]?\s*([^\n]+)',
        ]
        for pattern in naming_patterns:
            match = re.search(pattern, jd_text, re.IGNORECASE)
            if match:
                info.resume_naming = match.group(1).strip()
                break

        return info


# ==================== 简历定制器 ====================

class ResumeCustomizer:
    """简历定制器"""

    def customize(self, resume_path: str, jd_info: JDInfo, applicant_name: str = "",
                  custom_filename: str = None) -> tuple:
        """定制简历，返回(输出路径, 修改说明)

        Args:
            resume_path: 原始简历路径
            jd_info: JD信息
            applicant_name: 申请人姓名
            custom_filename: 自定义文件名（如果提供则直接使用）
        """
        import shutil

        # 验证原始文件存在
        if not os.path.exists(resume_path):
            raise FileNotFoundError(f"原始简历文件不存在: {resume_path}")

        # 检查原始文件大小
        original_size = os.path.getsize(resume_path)
        if original_size == 0:
            raise ValueError(f"原始简历文件大小为0: {resume_path}")

        output_dir = os.path.join(os.getcwd(), 'data', 'output', 'customized')
        os.makedirs(output_dir, exist_ok=True)

        # 生成文件名
        if custom_filename:
            # 使用传入的自定义文件名
            file_name = custom_filename
            # 移除可能的扩展名，因为后面会添加
            if file_name.endswith('.docx') or file_name.endswith('.pdf') or file_name.endswith('.doc'):
                file_name = os.path.splitext(file_name)[0]
        else:
            # 使用默认生成逻辑
            file_name = self._generate_file_name(jd_info, applicant_name)

        # 复制文件
        ext = os.path.splitext(resume_path)[1]
        output_path = os.path.join(output_dir, f"{file_name}{ext}")

        # 如果目标文件已存在，先删除
        if os.path.exists(output_path):
            os.remove(output_path)

        shutil.copy2(resume_path, output_path)

        # 验证复制后的文件
        if not os.path.exists(output_path):
            raise IOError(f"文件复制失败，目标文件不存在: {output_path}")

        copied_size = os.path.getsize(output_path)
        if copied_size != original_size:
            raise IOError(f"文件复制不完整: 原始{original_size}字节, 复制后{copied_size}字节")

        print(f"[简历处理] 原始文件: {resume_path} ({original_size} bytes)")
        print(f"[简历处理] 输出文件: {output_path} ({copied_size} bytes)")

        return output_path, [f"简历已保存为: {file_name}{ext}"]

    def extract_resume_content(self, resume_path: str) -> str:
        """提取简历文件中的文本内容"""
        if not os.path.exists(resume_path):
            return ""

        ext = os.path.splitext(resume_path)[1].lower()
        content = ""

        try:
            if ext == '.docx':
                # 使用 python-docx 读取 Word 文档
                try:
                    import docx
                    doc = docx.Document(resume_path)
                    content = '\n'.join([paragraph.text for paragraph in doc.paragraphs if paragraph.text.strip()])
                except ImportError:
                    print("[警告] 未安装 python-docx，无法读取 .docx 文件内容")
                    return ""
            elif ext == '.pdf':
                # 使用 PyPDF2 或 pdfplumber 读取 PDF
                try:
                    import pdfplumber
                    with pdfplumber.open(resume_path) as pdf:
                        content = '\n'.join([page.extract_text() or '' for page in pdf.pages])
                except ImportError:
                    print("[警告] 未安装 pdfplumber，无法读取 .pdf 文件内容")
                    return ""
            elif ext == '.doc':
                # .doc 格式较复杂，暂不支持
                print("[警告] .doc 格式暂不支持内容提取")
                return ""
        except Exception as e:
            print(f"[错误] 提取简历内容时出错: {e}")
            return ""

        # 限制内容长度，避免超出AI处理限制
        if len(content) > 3000:
            content = content[:3000] + "..."

        print(f"[简历处理] 内容提取完成: {len(content)} 字符")
        return content

    def _generate_file_name(self, jd_info: JDInfo, applicant_name: str) -> str:
        """根据JD命名格式生成文件名"""
        if not applicant_name:
            applicant_name = "求职者"

        naming_format = jd_info.resume_naming or "姓名-应聘职位"

        file_name = naming_format
        file_name = file_name.replace('姓名', applicant_name)
        file_name = file_name.replace('应聘公司', jd_info.company_name or '公司')
        file_name = file_name.replace('公司', jd_info.company_name or '公司')
        file_name = file_name.replace('应聘职位', jd_info.position_name or '职位')
        file_name = file_name.replace('职位', jd_info.position_name or '职位')
        file_name = file_name.replace('手机号', '13800138000')
        file_name = file_name.replace('电话', '13800138000')

        # 清理非法字符
        file_name = re.sub(r'[\\/*?:"<>|]', '-', file_name)

        return file_name


# ==================== 招聘信生成器 ====================

class CoverLetterGenerator:
    """招聘信生成器"""

    def __init__(self):
        self.kimi = KimiClient()

    def generate(self, jd_info: JDInfo, applicant_name: str = "求职者",
                 education_info: str = "应届毕业生", basic_info: 'BasicInfo' = None,
                 resume_content: str = "") -> str:
        """生成招聘信"""

        # 使用Kimi AI生成内容
        if self.kimi.available:
            content = self.kimi.generate_cover_letter_content(
                jd_info.raw_text,
                jd_info.company_name or '贵公司',
                jd_info.position_name or '该职位',
                applicant_name,
                basic_info,
                resume_content
            )
        else:
            # 默认内容 - 正式风格
            content = {
                'company_attraction': f"个人经历涉及数据分析、市场研究、行业研究等多个领域，与{jd_info.position_name or '该职位'}的要求高度契合。",
                'personal_match': f"在学术层面，我于{education_info}构建了扎实的知识体系。在实践中，我参与了多个项目，积累了丰富的实战经验。",
                'skills_experience': f"技能上，我精通Office套件，具备良好的数据分析能力和沟通协调能力。",
                'summary_skills': '专业知识、实践经验和协作能力'
            }

        # 为每个段落内容添加首行缩进（使用中文全角空格）
        indent = "　　"

        def add_indent(text):
            """为文本添加首行缩进，处理多行情况"""
            if not text:
                return text
            lines = text.strip().split('\n')
            indented_lines = []
            for line in lines:
                if line.strip():  # 只处理非空行
                    # 如果行首已经有缩进，则不添加
                    if not line.startswith('　　') and not line.startswith('  '):
                        line = indent + line
                indented_lines.append(line)
            return '\n'.join(indented_lines)

        # 准备模板变量，为段落内容添加首行缩进
        template_vars = {
            'applicant_name': applicant_name,
            'education_info': education_info,
            'work_mode': basic_info.work_mode if basic_info and basic_info.work_mode else '线下',
            'arrival_time': basic_info.arrival_time if basic_info and basic_info.arrival_time else '随时',
            'internship_duration': basic_info.internship_duration if basic_info and basic_info.internship_duration else '3个月',
            'work_days': basic_info.work_days_per_week if basic_info and basic_info.work_days_per_week else '5天',
            'phone': basic_info.phone if basic_info and basic_info.phone else '13800138000',
            'email': basic_info.email if basic_info and basic_info.email else f"{basic_info.phone if basic_info and basic_info.phone else '13800138000'}@163.com",
            'company_attraction': add_indent(content.get('company_attraction', f"个人经历涉及数据分析、市场研究等多个领域，与该职位的要求高度契合。")),
            'personal_match': add_indent(content.get('personal_match', f"在学术层面，我构建了扎实的知识体系，积累了丰富的实践经验。")),
            'skills_experience': add_indent(content.get('skills_experience', f"技能上，我精通Office套件，具备良好的数据分析能力和沟通协调能力。")),
            'summary_skills': content.get('summary_skills', '专业知识、实践经验和协作能力'),
            'date': datetime.now().strftime('%Y年%m月%d日')
        }

        # 填充模板
        cover_letter = COVER_LETTER_TEMPLATE.format(**template_vars)

        return cover_letter


# ==================== 邮件发送器 ====================

class EmailSender:
    """邮件发送器"""

    def send_email(self, recipient_email: str, subject: str, body: str,
                   attachments: List[str] = None) -> tuple:
        """发送邮件 - 优化邮件头避免垃圾邮件过滤"""
        try:
            import uuid
            import time

            # 从环境变量读取配置，如果没有则使用默认值
            acc = {
                'smtp_server': os.getenv('EMAIL_SMTP_SERVER', 'smtp.163.com'),
                'smtp_port': int(os.getenv('EMAIL_SMTP_PORT', '465')),
                'username': os.getenv('EMAIL_USERNAME', '13307785803@163.com'),
                'password': os.getenv('EMAIL_PASSWORD', 'SLqdjaFyziHdRt4f'),
            }

            print(f"[邮件发送] 开始发送邮件到: {recipient_email}")
            print(f"[邮件发送] 主题: {subject}")
            print(f"[邮件发送] 附件: {attachments}")

            # 从邮件正文中提取申请人姓名
            applicant_name = "求职者"
            try:
                first_line = body.split('\n')[0]
                if '，' in first_line:
                    applicant_name = first_line.split('，')[0]
            except:
                pass

            # 创建邮件 - 简化邮件头避免被判定为垃圾邮件
            msg = MIMEMultipart('mixed')

            # 核心邮件头 - 使用Header编码处理非ASCII字符
            from email.utils import formataddr
            from email.header import Header

            # From: 使用纯邮箱地址
            msg['From'] = acc['username']

            # To: 确保收件人邮箱是ASCII
            recipient_ascii = recipient_email  # 默认使用原始值
            try:
                # 尝试直接编码为ASCII
                recipient_ascii = recipient_email.encode('ascii').decode('ascii')
            except UnicodeEncodeError:
                # 如果邮箱包含非ASCII字符，提取纯ASCII部分
                import re
                email_match = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', recipient_email)
                if email_match:
                    recipient_ascii = email_match.group(0)
            msg['To'] = recipient_ascii

            # Subject: 使用Header编码
            msg['Subject'] = Header(subject, 'utf-8')
            # Date使用英文格式，避免中文系统locale问题
            msg['Date'] = time.strftime('%a, %d %b %Y %H:%M:%S +0800', time.gmtime(time.time() + 8*3600))

            # 添加简单的Message-ID
            msg['Message-ID'] = f"<{uuid.uuid4().hex}@163.com>"

            # 创建alternative部分（支持HTML和纯文本）
            msg_alternative = MIMEMultipart('alternative')
            msg.attach(msg_alternative)

            # 添加纯文本版本 - 添加随机标识避免被判定为群发邮件
            import random
            random_id = random.randint(1000, 9999)
            body_with_id = f"{body}\n\n--\n邮件ID: {random_id}"
            msg_alternative.attach(MIMEText(body_with_id, 'plain', 'utf-8'))

            # 添加HTML版本
            html_body = body_with_id.replace('\n', '<br>')
            html_content = f"""<!DOCTYPE html>
<html>
<head>
<meta charset="UTF-8">
<style>
body {{ font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 14px; line-height: 1.6; color: #333; }}
p {{ margin: 10px 0; }}
</style>
</head>
<body>
{html_body}
</body>
</html>"""
            msg_alternative.attach(MIMEText(html_content, 'html', 'utf-8'))

            # 添加附件（直接attach到msg，不要加到alternative）
            print(f"[邮件发送] 处理附件，共{len(attachments) if attachments else 0}个")
            if attachments:
                for file_path in attachments:
                    print(f"[邮件发送] 处理附件: {file_path}")
                    if os.path.exists(file_path):
                        try:
                            with open(file_path, 'rb') as f:
                                file_data = f.read()
                            print(f"[邮件发送] 文件读取成功，大小: {len(file_data)} bytes")

                            filename = os.path.basename(file_path)
                            ext = os.path.splitext(filename)[1].lower()
                            print(f"[邮件发送] 文件名: {filename}, 扩展名: {ext}")

                            # 根据文件扩展名设置正确的MIME类型
                            mime_types = {
                                '.docx': ('application', 'vnd.openxmlformats-officedocument.wordprocessingml.document'),
                                '.doc': ('application', 'msword'),
                                '.pdf': ('application', 'pdf'),
                            }
                            main_type, sub_type = mime_types.get(ext, ('application', 'octet-stream'))
                            print(f"[邮件发送] MIME类型: {main_type}/{sub_type}")

                            attachment = MIMEBase(main_type, sub_type)
                            attachment.set_payload(file_data)
                            encoders.encode_base64(attachment)
                            print(f"[邮件发送] Base64编码完成")

                            # 处理中文文件名 - 使用RFC 2231/2047编码
                            try:
                                # 尝试使用ASCII文件名
                                filename.encode('ascii')
                                disposition = f'attachment; filename="{filename}"'
                                attachment.add_header('Content-Disposition', disposition)
                            except UnicodeEncodeError:
                                # 需要编码非ASCII字符 - 使用RFC 2231格式
                                # 使用 quote 对 UTF-8 字节进行百分号编码
                                from urllib.parse import quote
                                encoded_filename = quote(filename, safe='')
                                disposition = f"attachment; filename*=utf-8''{encoded_filename}"
                                attachment.add_header('Content-Disposition', disposition)
                                # 同时添加旧版Content-Type中的name参数
                                attachment.add_header('Content-Type', f'{main_type}/{sub_type}; name="{encoded_filename}"')
                                print(f"[邮件发送] 附件头信息添加完成")
                            msg.attach(attachment)
                            print(f"[邮件发送] 附件已添加到邮件")
                        except Exception as e:
                            print(f"[邮件发送] 处理附件时出错: {e}")
                            import traceback
                            traceback.print_exc()
                    else:
                        print(f"[警告] 附件文件不存在: {file_path}")

            print(f"[邮件发送] 邮件内容构建完成，总大小约: {len(msg.as_string())} bytes")

            # 发送 - 优化SSL设置
            print(f"[邮件发送] 连接SMTP服务器: {acc['smtp_server']}:{acc['smtp_port']}")
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE

            try:
                with smtplib.SMTP_SSL(acc['smtp_server'], acc['smtp_port'], context=context) as server:
                    print(f"[邮件发送] 正在登录...")
                    server.login(acc['username'], acc['password'])
                    print(f"[邮件发送] 登录成功，正在发送...")
                    # 使用处理后的ASCII收件人地址
                    server.sendmail(acc['username'], [recipient_ascii], msg.as_string())
                    print(f"[邮件发送] 发送成功！")
            except smtplib.SMTPAuthenticationError as e:
                print(f"[邮件发送] 登录失败: {e}")
                return False, f"邮箱登录失败，请检查用户名和密码/授权码。错误: {e}"
            except smtplib.SMTPException as e:
                print(f"[邮件发送] SMTP错误: {e}")
                return False, f"SMTP错误: {e}"

            return True, ""
        except Exception as e:
            import traceback
            error_detail = traceback.format_exc()
            print(f"[邮件发送] 未预料的错误: {e}")
            print(f"[邮件发送] 详细错误: {error_detail}")
            return False, f"{e}\n{error_detail}"


# ==================== 基本信息填写对话框 ====================

class BasicInfoDialog(QDialog):
    """基本信息填写对话框 - 支持智能识别和手动填写两种模式"""

    def __init__(self, basic_info: BasicInfo = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("第一步：填写基本信息")
        self.setMinimumSize(600, 700)
        self.basic_info = basic_info or BasicInfo()

        self.init_ui()
        self.load_data()

    def init_ui(self):
        layout = QVBoxLayout(self)

        # 说明
        info_label = QLabel("填写您的基本信息，用于自动填充JD中的占位符和生成招聘信")
        info_label.setStyleSheet("color: #666; padding: 10px; background: #f0f8ff; border-radius: 5px;")
        info_label.setWordWrap(True)
        layout.addWidget(info_label)

        # 模式选择按钮
        mode_layout = QHBoxLayout()
        self.smart_mode_btn = QPushButton("🤖 智能识别模式")
        self.manual_mode_btn = QPushButton("✏️ 手动填写模式")

        for btn in [self.smart_mode_btn, self.manual_mode_btn]:
            btn.setCheckable(True)
            btn.setStyleSheet("""
                QPushButton {
                    padding: 8px 20px;
                    border-radius: 4px;
                    font-size: 13px;
                }
                QPushButton:checked {
                    background-color: #007bff;
                    color: white;
                }
                QPushButton:!checked {
                    background-color: #e9ecef;
                    color: #333;
                }
            """)

        self.smart_mode_btn.clicked.connect(lambda: self.switch_mode('smart'))
        self.manual_mode_btn.clicked.connect(lambda: self.switch_mode('manual'))

        mode_layout.addWidget(self.smart_mode_btn)
        mode_layout.addWidget(self.manual_mode_btn)
        mode_layout.addStretch()
        layout.addLayout(mode_layout)

        # 分隔线
        line = QLabel()
        line.setFrameStyle(QLabel.HLine)
        line.setStyleSheet("background-color: #ddd; max-height: 1px;")
        layout.addWidget(line)

        # 堆叠窗口 - 两种模式
        self.stack = QStackedWidget()

        # ===== 智能识别模式页面 =====
        self.smart_page = QWidget()
        smart_layout = QVBoxLayout(self.smart_page)

        smart_tip = QLabel("💡 粘贴一段包含个人信息的文字，系统会自动提取关键信息\n\n示例：\n我叫张三，北京大学计算机专业研二在读，想找一份Python开发的实习工作，\n可以实习6个月，随时可以到岗，希望在北京线下实习，每周可以工作5天。")
        smart_tip.setStyleSheet("color: #666; background: #fff3cd; padding: 10px; border-radius: 5px;")
        smart_tip.setWordWrap(True)
        smart_layout.addWidget(smart_tip)

        self.smart_text = QTextEdit()
        self.smart_text.setPlaceholderText("请粘贴您的个人信息...")
        self.smart_text.setMinimumHeight(200)
        smart_layout.addWidget(self.smart_text)

        self.extract_btn = QPushButton("🔍 自动识别信息")
        self.extract_btn.setStyleSheet("""
            QPushButton {
                background-color: #17a2b8;
                color: white;
                padding: 10px;
                border-radius: 5px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #138496;
            }
        """)
        self.extract_btn.clicked.connect(self.extract_info_from_text)
        smart_layout.addWidget(self.extract_btn)

        # 识别结果显示
        self.extract_result_label = QLabel("")
        self.extract_result_label.setStyleSheet("color: #28a745; padding: 5px;")
        self.extract_result_label.setWordWrap(True)
        smart_layout.addWidget(self.extract_result_label)

        smart_layout.addStretch()

        # ===== 手动填写模式页面 =====
        self.manual_page = QWidget()
        manual_layout = QVBoxLayout(self.manual_page)

        # 创建滚动区域
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_widget = QWidget()
        form_layout = QFormLayout(scroll_widget)
        form_layout.setSpacing(10)

        # 姓名（必填）
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("您的真实姓名")
        form_layout.addRow("*姓名：", self.name_edit)

        # 手机号（必填）
        self.phone_edit = QLineEdit()
        self.phone_edit.setPlaceholderText("13800138000")
        form_layout.addRow("*手机号：", self.phone_edit)

        # 邮箱
        self.email_edit = QLineEdit()
        self.email_edit.setPlaceholderText("example@email.com")
        form_layout.addRow("邮箱：", self.email_edit)

        # 学校
        self.school_edit = QLineEdit()
        self.school_edit.setPlaceholderText("如：北京大学")
        form_layout.addRow("学校：", self.school_edit)

        # 专业
        self.major_edit = QLineEdit()
        self.major_edit.setPlaceholderText("如：计算机科学与技术")
        form_layout.addRow("专业：", self.major_edit)

        # 学历
        self.education_edit = QLineEdit()
        self.education_edit.setPlaceholderText("如：本科、硕士")
        form_layout.addRow("学历：", self.education_edit)

        # 年级
        self.grade_edit = QLineEdit()
        self.grade_edit.setPlaceholderText("如：大三、研二")
        form_layout.addRow("年级：", self.grade_edit)

        # 分隔线
        line2 = QLabel("以下信息将自动填充到JD要求中：")
        line2.setStyleSheet("color: #0066cc; font-weight: bold; margin-top: 10px;")
        form_layout.addRow(line2)

        # 实习时长
        self.duration_edit = QLineEdit()
        self.duration_edit.setPlaceholderText("如：3个月、6个月、长期")
        form_layout.addRow("实习时长：", self.duration_edit)

        # 到岗时间
        self.arrival_edit = QLineEdit()
        self.arrival_edit.setPlaceholderText("如：随时、一周后、一个月后")
        form_layout.addRow("到岗时间：", self.arrival_edit)

        # 工作模式
        self.work_mode_edit = QLineEdit()
        self.work_mode_edit.setPlaceholderText("如：线下、线上、混合")
        form_layout.addRow("工作模式：", self.work_mode_edit)

        # 每周天数
        self.work_days_edit = QLineEdit()
        self.work_days_edit.setPlaceholderText("如：5天、3-4天")
        form_layout.addRow("每周工作天数：", self.work_days_edit)

        # 城市
        self.city_edit = QLineEdit()
        self.city_edit.setPlaceholderText("如：北京、上海、远程")
        form_layout.addRow("所在/期望城市：", self.city_edit)

        # 个人优势（带AI生成按钮）
        advantages_layout = QHBoxLayout()
        self.advantages_edit = QTextEdit()
        self.advantages_edit.setPlaceholderText("简要描述您的个人优势，用于生成招聘信...")
        self.advantages_edit.setMaximumHeight(80)
        advantages_layout.addWidget(self.advantages_edit)

        # AI生成按钮
        self.ai_gen_btn = QPushButton("✨ AI生成")
        self.ai_gen_btn.setStyleSheet("""
            QPushButton {
                background-color: #9c27b0;
                color: white;
                padding: 8px 12px;
                border-radius: 4px;
                font-size: 12px;
            }
            QPushButton:hover {
                background-color: #7b1fa2;
            }
            QPushButton:disabled {
                background-color: #ccc;
            }
        """)
        self.ai_gen_btn.setToolTip("使用Kimi AI根据已填写的信息生成个人优势")
        self.ai_gen_btn.clicked.connect(self.generate_advantage_with_ai)
        advantages_layout.addWidget(self.ai_gen_btn)

        form_layout.addRow("个人优势：", advantages_layout)

        scroll.setWidget(scroll_widget)
        manual_layout.addWidget(scroll)

        # 添加到堆叠窗口
        self.stack.addWidget(self.smart_page)
        self.stack.addWidget(self.manual_page)
        layout.addWidget(self.stack)

        # 按钮
        btn_layout = QHBoxLayout()

        self.save_btn = QPushButton("💾 保存信息")
        self.save_btn.setStyleSheet("""
            QPushButton {
                background-color: #28a745;
                color: white;
                padding: 10px 20px;
                border-radius: 5px;
                font-size: 14px;
            }
            QPushButton:hover {
                background-color: #218838;
            }
        """)
        self.save_btn.clicked.connect(self.save_and_close)

        self.cancel_btn = QPushButton("取消")
        self.cancel_btn.clicked.connect(self.reject)

        btn_layout.addStretch()
        btn_layout.addWidget(self.cancel_btn)
        btn_layout.addWidget(self.save_btn)

        layout.addLayout(btn_layout)

        # 默认选择智能识别模式
        self.switch_mode('smart')

    def switch_mode(self, mode):
        """切换模式"""
        if mode == 'smart':
            self.smart_mode_btn.setChecked(True)
            self.manual_mode_btn.setChecked(False)
            self.stack.setCurrentIndex(0)
        else:
            self.smart_mode_btn.setChecked(False)
            self.manual_mode_btn.setChecked(True)
            self.stack.setCurrentIndex(1)

    def extract_info_from_text(self):
        """从文本中智能提取信息"""
        text = self.smart_text.toPlainText().strip()
        if not text:
            QMessageBox.warning(self, "提示", "请先粘贴一段包含个人信息的文字！")
            return

        # 禁用按钮防止重复点击
        self.extract_btn.setEnabled(False)
        self.extract_btn.setText("识别中...")
        self.extract_result_label.setText("正在分析文本...")
        QApplication.processEvents()

        try:
            # 使用正则表达式提取信息
            extracted = self._extract_with_regex(text)

            # 使用Kimi AI生成个人优势总结（带超时）
            self.extract_result_label.setText("正在使用Kimi AI分析个人优势...")
            QApplication.processEvents()

            try:
                ai_advantage = self._generate_advantage_with_ai(text)
                if ai_advantage:
                    extracted['personal_advantages'] = ai_advantage
            except Exception as e:
                print(f"AI生成个人优势失败: {e}")
                # 如果AI失败，保持正则提取的结果

            # 将提取的信息填入手动表单
            self._fill_manual_form(extracted)

            # 显示识别结果摘要
            result_text = "✅ 已识别以下信息（请切换到手动模式检查并补充）：\n"
            for key, value in extracted.items():
                if value:
                    # 个人优势可能较长，截断显示
                    if key == 'personal_advantages' and len(str(value)) > 30:
                        result_text += f"  • {key}: {str(value)[:27]}...\n"
                    else:
                        result_text += f"  • {key}: {value}\n"

            self.extract_result_label.setText(result_text)

            # 提示用户切换到手动模式检查
            reply = QMessageBox.question(
                self,
                "识别完成",
                "信息已自动提取并填入表单。\n是否切换到手动模式进行检查和补充？",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self.switch_mode('manual')

        except Exception as e:
            QMessageBox.critical(self, "错误", f"识别过程出错: {e}")
        finally:
            # 恢复按钮状态
            self.extract_btn.setEnabled(True)
            self.extract_btn.setText("🔍 自动识别信息")

    def _generate_advantage_with_ai(self, text: str) -> str:
        """使用Kimi AI生成个人优势总结"""
        try:
            # 检查Kimi是否可用
            kimi = KimiClient()
            if not kimi.available:
                return None

            prompt = f"""请根据以下个人信息，总结一段简洁有力的个人优势描述（用于求职简历）。

要求：
1. 30-60字左右，简洁有力
2. 突出核心技能和竞争力
3. 符合求职场景，专业但不生硬
4. 直接输出总结内容，不要解释

个人信息：
{text}

个人优势总结："""

            result = kimi.generate_text(prompt)
            if result:
                # 清理结果
                result = result.strip().replace('"', '').replace("'", "")
                # 限制长度
                if len(result) > 100:
                    result = result[:97] + '...'
                return result
        except Exception as e:
            print(f"AI生成失败: {e}")
        return None

    def generate_advantage_with_ai(self):
        """手动模式下调用AI生成个人优势"""
        # 收集当前表单中的信息
        name = self.name_edit.text().strip()
        school = self.school_edit.text().strip()
        major = self.major_edit.text().strip()
        education = self.education_edit.text().strip()
        grade = self.grade_edit.text().strip()
        duration = self.duration_edit.text().strip()
        arrival = self.arrival_edit.text().strip()
        work_mode = self.work_mode_edit.text().strip()
        work_days = self.work_days_edit.text().strip()
        city = self.city_edit.text().strip()

        if not name:
            QMessageBox.warning(self, "提示", "请先填写姓名！")
            return

        # 构建个人信息文本
        info_text = f"我叫{name}"
        if school:
            info_text += f"，{school}"
        if major:
            info_text += f"{major}专业"
        if education:
            info_text += f"{education}"
        if grade:
            info_text += f"{grade}在读"
        if duration:
            info_text += f"，可以实习{duration}"
        if arrival:
            info_text += f"，{arrival}可以到岗"
        if work_mode:
            info_text += f"，希望{work_mode}实习"
        if work_days:
            info_text += f"，每周{work_days}"
        if city:
            info_text += f"，base在{city}"

        # 显示等待提示
        self.ai_gen_btn.setEnabled(False)
        self.ai_gen_btn.setText("生成中...")
        QApplication.processEvents()

        try:
            # 调用AI生成
            advantage = self._generate_advantage_with_ai(info_text)
            if advantage:
                self.advantages_edit.setText(advantage)
                QMessageBox.information(self, "成功", "AI已生成个人优势！")
            else:
                QMessageBox.warning(self, "提示", "AI生成失败，请检查API配置或手动填写。")
        except Exception as e:
            QMessageBox.critical(self, "错误", f"AI生成出错: {e}")
        finally:
            self.ai_gen_btn.setEnabled(True)
            self.ai_gen_btn.setText("✨ AI生成")

    def _extract_with_regex(self, text: str) -> dict:
        """智能提取信息 - 增强版，支持多种表达方式和上下文推断"""
        extracted = {}
        text = text.strip()

        # ========== 1. 姓名提取（最全面的模式） ==========
        # 先尝试最常见的自我介绍模式
        name_patterns = [
            r'(?:我叫|我是|我的名字是|姓名[:：]?\s*|名字[:：]?\s*)([\u4e00-\u9fa5]{2,4})(?:，|,|\s|$)',  # 我叫张三
            r'(?:本人)?([\u4e00-\u9fa5]{2,4})[,，\s]*(?:\d{11}|1[3-9]\d{9})',  # 张三 13800138000
            r'([\u4e00-\u9fa5]{2,4})[,，\s]*(?:男|女|就读于|毕业于|在.*?读)',  # 张三，男 / 张三，就读于
            r'([\u4e00-\u9fa5]{2,4})[,，\s]*(?:北京大学|清华|复旦|交大|浙大|南大|武大|中大|华科|哈工大|西交)',  # 张三，北京大学
            r'^(?!.*(?:公司|岗位|职位))([\u4e00-\u9fa5]{2,4})(?:申请|应聘|求职|找)',  # 开头：张三申请
        ]
        for pattern in name_patterns:
            match = re.search(pattern, text)
            if match:
                name = match.group(1)
                # 过滤掉可能是学校或公司的词
                if not any(word in name for word in ['大学', '学院', '公司', '科技', '有限']):
                    extracted['name'] = name
                    break

        # ========== 2. 手机号提取 ==========
        phone_match = re.search(r'(1[3-9]\d{9})', text)
        if phone_match:
            extracted['phone'] = phone_match.group(1)

        # ========== 3. 邮箱提取 ==========
        email_match = re.search(r'([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})', text)
        if email_match:
            extracted['email'] = email_match.group(1)

        # ========== 4. 学校和学历综合提取 ==========
        # 常见大学列表（扩展版）- 按长度降序排列，避免短名称匹配错误
        universities = [
            '中国科学技术大学', '北京航空航天大学', '哈尔滨工业大学', '北京理工大学',
            '对外经济贸易大学', '中南财经政法大学', '南京航空航天大学', '南京理工大学',
            '西安电子科技大学', '哈尔滨工程大学', '中国科学院大学', '中国社会科学院大学',
            '首都经济贸易大学', '北京第二外国语学院', '北京信息科技大学', '四川农业大学',
            '西南科技大学', '西南财经大学', '成都理工大学', '成都信息工程大学',
            '四川师范大学', '北京工业大学', '北方工业大学', '北京工商大学', '北京服装学院',
            '北京印刷学院', '北京建筑大学', '北京石油化工学院', '北京电子科技学院',
            '中国劳动关系学院', '首都师范大学', '西华大学', '成都大学',
            '清华大学', '北京大学', '复旦大学', '上海交通大学', '浙江大学', '南京大学',
            '华中科技大学', '武汉大学', '西安交通大学', '中山大学', '同济大学',
            '四川大学', '东南大学', '中国人民大学', '北京师范大学', '南开大学', '天津大学',
            '山东大学', '中南大学', '西北工业大学', '厦门大学', '华南理工大学', '吉林大学',
            '电子科技大学', '湖南大学', '重庆大学', '华东师范大学', '大连理工大学',
            '中国农业大学', '北京交通大学', '北京科技大学', '华东理工大学', '北京邮电大学',
            '上海财经大学', '中央财经大学', '中国政法大学', '北京外国语大学',
            '上海外国语大学', '北京语言大学', '中国传媒大学', '北京林业大学',
            '中国矿业大学', '中国地质大学', '中国石油大学', '河海大学', '江南大学',
            '南京农业大学', '合肥工业大学', '武汉理工大学', '华中师范大学',
            '华中农业大学', '中南民族大学', '西南交通大学', '西南大学',
        ]

        # 先尝试匹配完整大学名称
        for uni in universities:
            if uni in text:
                extracted['school'] = uni
                break

        # 如果没匹配到，再用正则（更精确的边界匹配）
        if 'school' not in extracted:
            school_patterns = [
                r'(?:就读于|毕业于|在|来自|是)\s*([\u4e00-\u9fa5]{2,6}(?:大学|学院|研究所|研究院))(?:的|就读|毕业|读|学习|，|,|\s|$)',
                r'([\u4e00-\u9fa5]{2,6}(?:大学|学院))(?:的)?(?:计算机|软件|电子|信息|经济|管理|法学|文学|理学|工学|专业)',
                r'([\u4e00-\u9fa5]{2,6}(?:大学|学院))[^\u4e00-\u9fa5]',
            ]
            for pattern in school_patterns:
                match = re.search(pattern, text)
                if match:
                    school = match.group(1)
                    # 确保学校名不包含专业词汇
                    if len(school) >= 4 and not any(word in school for word in ['专业', '计算机', '软件']):
                        extracted['school'] = school
                        break

        # ========== 5. 专业和年级推断（修复版） ==========
        # 常见专业列表 - 按长度降序，优先匹配完整专业名
        majors = [
            '计算机科学与技术', '软件工程', '人工智能', '数据科学', '网络安全',
            '信息安全', '数字媒体', '视觉传达', '机械工程', '电子工程',
            '电子信息', '通信工程', '信息工程', '自动化', '电气工程',
            '土木工程', '建筑学', '工商管理', '市场营销', '投资学',
            '经济学', '金融学', '会计学', '财务管理', '人力资源', '法学',
            '汉语言文学', '国际关系', '新闻学', '传播学', '广告学',
            '心理学', '社会学', '历史学', '政治学', '教育学',
            '工业设计', '产品设计', '游戏设计', '音乐学', '美术学',
            '体育学', '医学', '药学', '护理学', '化学',
            '生物学', '物理学', '数学', '英语', '日语',
            '韩语', '法语', '德语', '中文', '外语',
            '大数据', '云计算', '区块链', '物联网', '机器学习',
            '计算机', '软件',
        ]

        # 首先尝试从"XX专业"格式中直接提取
        major_with_suffix = re.search(r'([\u4e00-\u9fa5]{2,10}专业)', text)
        if major_with_suffix:
            full_major = major_with_suffix.group(1)
            # 检查是否是已知专业
            for known_major in majors:
                if known_major in full_major:
                    extracted['major'] = full_major
                    break
            else:
                # 未知专业也保留
                extracted['major'] = full_major

        # 如果没匹配到，尝试匹配列表中的专业名
        if 'major' not in extracted:
            for major in majors:
                # 检查专业名+"专业"是否在文本中
                if f"{major}专业" in text:
                    extracted['major'] = f"{major}专业"
                    break
                elif major in text:
                    # 确保不是其他词的一部分（前后都不是汉字）
                    idx = text.find(major)
                    before = text[idx-1] if idx > 0 else ''
                    after = text[idx+len(major)] if idx+len(major) < len(text) else ''
                    # 前面不是汉字，或者后面不是汉字（或已到结尾）
                    is_word_boundary = (
                        (not before or not ('\u4e00' <= before <= '\u9fff')) or
                        (not after or not ('\u4e00' <= after <= '\u9fff'))
                    )
                    if is_word_boundary:
                        extracted['major'] = f"{major}专业"
                        break

        # 如果没匹配到，再用正则（改进版）
        if 'major' not in extracted:
            major_patterns = [
                r'(?:学|读|是|的)\s*([\u4e00-\u9fa5]{2,10}专业)(?:的|，|,|\s|$)',
                r'(?:专业是|专业[:：])\s*([\u4e00-\u9fa5]{2,10})(?:专业|系|方向)?',
                r'([\u4e00-\u9fa5]{2,8}(?:工程|科学|技术))(?:专业|系)?',
            ]
            for pattern in major_patterns:
                match = re.search(pattern, text)
                if match:
                    major = match.group(1)
                    if '专业' not in major:
                        major += '专业'
                    extracted['major'] = major
                    break

        # ========== 6. 学历和年级推断 ==========
        # 学历关键词
        education_keywords = {
            '本科': ['本科', '学士', 'undergraduate', 'bachelor'],
            '硕士': ['硕士', '研究生', 'master', '研一', '研二', '研三'],
            '博士': ['博士', '博士生', 'phd', 'doctor', '博一', '博二', '博三'],
            '大专': ['大专', '专科', '高职', 'associate'],
        }

        for edu, keywords in education_keywords.items():
            if any(kw in text for kw in keywords):
                extracted['education'] = edu
                break

        # 年级提取
        grade_patterns = [
            r'(大一|大二|大三|大四|研一|研二|研三|博一|博二|博三)',
            r'(大[一二三四])',
            r'(研[一二三])',
            r'(博[一二三])',
        ]
        for pattern in grade_patterns:
            match = re.search(pattern, text)
            if match:
                grade = match.group(1)
                extracted['grade'] = grade
                # 根据年级推断学历
                if grade.startswith('大') and 'education' not in extracted:
                    extracted['education'] = '本科'
                elif grade.startswith('研') and 'education' not in extracted:
                    extracted['education'] = '硕士'
                elif grade.startswith('博') and 'education' not in extracted:
                    extracted['education'] = '博士'
                break

        # ========== 7. 实习时长提取（再次修复版） ==========
        duration_found = False

        # 先匹配特殊词
        if '半年' in text:
            extracted['internship_duration'] = '6个月'
            duration_found = True
        elif '一年' in text or '12个月' in text:
            extracted['internship_duration'] = '12个月'
            duration_found = True
        elif '两年' in text or '24个月' in text:
            extracted['internship_duration'] = '24个月'
            duration_found = True
        elif '三年' in text or '36个月' in text:
            extracted['internship_duration'] = '36个月'
            duration_found = True
        elif '长期' in text:
            extracted['internship_duration'] = '长期'
            duration_found = True
        elif '短期' in text:
            extracted['internship_duration'] = '短期'
            duration_found = True

        # 再匹配数字+月（支持"6个月"、"6月"、"六个月"、"4个月及以上"）
        if not duration_found:
            duration_patterns = [
                # 优先匹配带后缀的：4个月及以上、3个月以上、6个月起
                r'(?:实习|工作|时长|周期)?[:：]?\s*(\d+)\s*(?:个)?[月个月]+(及以上|以上|起|\+)',
                # 范围：3-6个月、3到6个月
                r'(\d+)\s*[-~～至到]\s*(\d+)\s*(?:个)?[月个月]+',
                # 基本匹配
                r'(?:实习|工作|时长|周期)?[:：]?\s*(\d+)\s*(?:个)?[月个月]+',
                r'(?:可|能|希望)?(?:实习|工作)\s*(\d+)\s*(?:个)?[月个月]+',
                r'至少(\d+)\s*(?:个)?[月个月]+',
                r'(?:实习|工作)\s*(\d+)\s*(?:个)?[月个月]+',
                r'(\d+)\s*(?:个)?[月个月]+(?:实习|工作|时长)',
            ]
            for pattern in duration_patterns:
                match = re.search(pattern, text)
                if match:
                    if len(match.groups()) >= 2 and match.group(2) and match.group(2).isdigit():
                        # 范围如 "3-6个月"
                        extracted['internship_duration'] = f"{match.group(1)}-{match.group(2)}个月"
                        duration_found = True
                        break
                    elif len(match.groups()) >= 2 and match.group(2) in ['及以上', '以上', '起', '+']:
                        # 带后缀如 "4个月及以上"
                        num = match.group(1)
                        suffix = match.group(2)
                        if suffix == '+':
                            suffix = '以上'
                        extracted['internship_duration'] = f"{num}个月{suffix}"
                        duration_found = True
                        break
                    else:
                        num = match.group(1)
                        extracted['internship_duration'] = num + '个月'
                        duration_found = True
                        break

        # 匹配中文数字（三、四、五、六...个月、四个月及以上）
        if not duration_found:
            chinese_num = {'一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9, '十': 10}
            for cn, num in chinese_num.items():
                # 优先匹配带后缀的
                for suffix in ['及以上', '以上', '起']:
                    if f'{cn}个月{suffix}' in text or f'{cn}月{suffix}' in text:
                        extracted['internship_duration'] = f'{num}个月{suffix}'
                        duration_found = True
                        break
                if duration_found:
                    break
                # 基本匹配
                if f'{cn}个月' in text or f'{cn}月' in text:
                    extracted['internship_duration'] = f'{num}个月'
                    duration_found = True
                    break

        # ========== 8. 到岗时间提取 ==========
        arrival_patterns = [
            r'(随时|立即|马上|即刻)(?:可以到岗|到岗|入职|入职|上班)',
            r'(?:可以到岗|到岗|入职|上班)?\s*(随时|立即|马上)',
            r'(\d+)\s*(?:天|周|个?月)(?:后|之后|以后)(?:可以到岗|到岗|入职|上班)?',
            r'(?:需要|大概|约)?(\d+)\s*(?:天|周|个?月)的?通知期',
            r'(一周内|两周内|一个月内|近期|年后|下学期)',
            r'(?:到岗|入职|上班)[:：]?\s*(.+?)(?:，|。|,|;|；|$)',
        ]
        for pattern in arrival_patterns:
            match = re.search(pattern, text)
            if match:
                arrival = match.group(1)
                if arrival in ['随时', '立即', '马上', '即刻']:
                    extracted['arrival_time'] = '随时'
                else:
                    extracted['arrival_time'] = arrival
                break

        # ========== 9. 工作模式提取 ==========
        work_mode_keywords = {
            '线下': ['线下', '现场', 'on-site', 'onsite', '坐班', '到司', '到公司', '现场办公'],
            '线上': ['线上', '远程', 'remote', '居家', '在家', '线上办公', '远程办公'],
            '混合': ['混合', 'hybrid', '灵活', '弹性'],
        }
        for mode, keywords in work_mode_keywords.items():
            if any(kw in text.lower() for kw in keywords):
                extracted['work_mode'] = mode
                break

        # ========== 10. 每周工作天数提取 ==========
        days_patterns = [
            r'(\d+)[-\s]*(?:天|天/周|天每周|days?)',
            r'每周[:：]?\s*(\d+)[-\s]*(?:天|日)',
            r'一周[:：]?\s*(\d+)[-\s]*(?:天|日)',
            r'([3-5])[-~～\s]*([4-5])\s*(?:天|日)',
            r'(全职)',
            r'(?:工作|实习)\s*(\d+)\s*(?:天|日)',
        ]
        for pattern in days_patterns:
            match = re.search(pattern, text.lower())
            if match:
                if '全职' in match.group(0):
                    extracted['work_days_per_week'] = '5天'
                elif len(match.groups()) >= 2 and match.group(2):
                    extracted['work_days_per_week'] = f"{match.group(1)}-{match.group(2)}天"
                else:
                    days = match.group(1)
                    if days.isdigit() and 1 <= int(days) <= 7:
                        extracted['work_days_per_week'] = days + '天'
                break

        # ========== 11. 城市提取 ==========
        cities = [
            '北京', '上海', '广州', '深圳', '杭州', '成都', '武汉', '西安', '南京', '重庆',
            '天津', '苏州', '长沙', '郑州', '沈阳', '青岛', '宁波', '东莞', '无锡', '佛山',
            '合肥', '大连', '福州', '厦门', '哈尔滨', '济南', '温州', '南宁', '长春', '泉州',
            '石家庄', '贵阳', '南昌', '金华', '常州', '珠海', '惠州', '嘉兴', '南通', '中山',
            '太原', '徐州', '绍兴', '烟台', '兰州', '台州', '海口', '乌鲁木齐', '呼和浩特',
            '银川', '西宁', '拉萨', '柳州', '桂林', '三亚', '大理', '丽江', '香格里拉',
        ]

        # 先找明确的base/城市表达
        city_patterns = [
            r'(?:base| Base|BASE|工作地|期望城市|意向城市|所在城市|城市)[:：]?\s*([\u4e00-\u9fa5]{2,6})',
            r'(?:在|去|到|于|回|往)\s*([\u4e00-\u9fa5]{2,6})(?:工作|实习|发展|就业|生活)',
            r'([\u4e00-\u9fa5]{2,6})\s*(?:地区|区域|城市)?\s*(?:工作|实习|岗位|机会)',
        ]
        for pattern in city_patterns:
            match = re.search(pattern, text)
            if match:
                city = match.group(1)
                if city in cities or '市' in city:
                    extracted['city'] = city.replace('市', '')
                    break

        # 如果没找到，直接匹配城市名
        if 'city' not in extracted:
            for city in cities:
                if city in text:
                    # 确保不是学校名的一部分（如北京大学包含北京）
                    if not re.search(f'{city}大学', text):
                        extracted['city'] = city
                        break

        # ========== 12. 个人优势提取（留空，由AI生成） ==========
        # 个人优势现在由Kimi AI智能生成，不再使用正则提取
        # 这样可以根据全文内容生成更个性化、更专业的优势总结

        return extracted

    def _fill_manual_form(self, extracted: dict):
        """将提取的信息填入手动表单"""
        if extracted.get('name'):
            self.name_edit.setText(extracted['name'])
        if extracted.get('phone'):
            self.phone_edit.setText(extracted['phone'])
        if extracted.get('email'):
            self.email_edit.setText(extracted['email'])
        if extracted.get('school'):
            self.school_edit.setText(extracted['school'])
        if extracted.get('major'):
            self.major_edit.setText(extracted['major'])
        if extracted.get('education'):
            self.education_edit.setText(extracted['education'])
        if extracted.get('grade'):
            self.grade_edit.setText(extracted['grade'])
        if extracted.get('internship_duration'):
            self.duration_edit.setText(extracted['internship_duration'])
        if extracted.get('arrival_time'):
            self.arrival_edit.setText(extracted['arrival_time'])
        if extracted.get('work_mode'):
            self.work_mode_edit.setText(extracted['work_mode'])
        if extracted.get('work_days_per_week'):
            self.work_days_edit.setText(extracted['work_days_per_week'])
        if extracted.get('city'):
            self.city_edit.setText(extracted['city'])
        if extracted.get('personal_advantages'):
            self.advantages_edit.setText(extracted['personal_advantages'])

    def load_data(self):
        """加载已有数据到手动表单"""
        self.name_edit.setText(self.basic_info.name)
        self.phone_edit.setText(self.basic_info.phone)
        self.email_edit.setText(self.basic_info.email)
        self.school_edit.setText(self.basic_info.school)
        self.major_edit.setText(self.basic_info.major)
        self.education_edit.setText(self.basic_info.education)
        self.grade_edit.setText(self.basic_info.grade)
        self.duration_edit.setText(self.basic_info.internship_duration)
        self.arrival_edit.setText(self.basic_info.arrival_time)
        self.work_mode_edit.setText(self.basic_info.work_mode)
        self.work_days_edit.setText(self.basic_info.work_days_per_week)
        self.city_edit.setText(self.basic_info.city)
        self.advantages_edit.setText(self.basic_info.personal_advantages)

        # 如果有数据，也填充智能识别框（用于编辑）
        if self.basic_info.name:
            smart_text = f"我叫{self.basic_info.name}"
            if self.basic_info.school:
                smart_text += f"，{self.basic_info.school}"
            if self.basic_info.major:
                smart_text += f"{self.basic_info.major}"
            if self.basic_info.grade:
                smart_text += f"{self.basic_info.grade}"
            if self.basic_info.internship_duration:
                smart_text += f"，可以实习{self.basic_info.internship_duration}"
            if self.basic_info.arrival_time:
                smart_text += f"，{self.basic_info.arrival_time}到岗"
            if self.basic_info.work_mode:
                smart_text += f"，希望{self.basic_info.work_mode}工作"
            if self.basic_info.city:
                smart_text += f"，base在{self.basic_info.city}"
            self.smart_text.setText(smart_text)

    def save_and_close(self):
        """保存并关闭"""
        print("[DEBUG] save_and_close called")
        # 从手动表单获取数据
        self.basic_info.name = self.name_edit.text().strip()
        self.basic_info.phone = self.phone_edit.text().strip()
        self.basic_info.email = self.email_edit.text().strip()
        self.basic_info.school = self.school_edit.text().strip()
        self.basic_info.major = self.major_edit.text().strip()
        self.basic_info.education = self.education_edit.text().strip()
        self.basic_info.grade = self.grade_edit.text().strip()
        self.basic_info.internship_duration = self.duration_edit.text().strip()
        self.basic_info.arrival_time = self.arrival_edit.text().strip()
        self.basic_info.work_mode = self.work_mode_edit.text().strip()
        self.basic_info.work_days_per_week = self.work_days_edit.text().strip()
        self.basic_info.city = self.city_edit.text().strip()
        self.basic_info.personal_advantages = self.advantages_edit.toPlainText().strip()

        print(f"[DEBUG] Name: {self.basic_info.name}, Phone: {self.basic_info.phone}")

        # 验证必填项
        if not self.basic_info.name:
            QMessageBox.warning(self, "提示", "请填写姓名！")
            self.switch_mode('manual')
            return

        if not self.basic_info.phone:
            QMessageBox.warning(self, "提示", "请填写手机号！")
            self.switch_mode('manual')
            return

        # 保存到文件
        try:
            if ConfigManager.save_basic_info(self.basic_info):
                QMessageBox.information(self, "成功", "基本信息已保存！")
            else:
                QMessageBox.warning(self, "警告", "保存到文件失败，但当前会话的信息已更新。")
            print("[DEBUG] Calling accept() to close dialog")
            self.accept()
        except Exception as e:
            print(f"[DEBUG] Error in save_and_close: {e}")
            QMessageBox.critical(self, "错误", f"保存时出错: {e}")
            self.accept()


# ==================== 招聘信编辑对话框 ====================

class CoverLetterEditDialog(QDialog):
    """招聘信和邮件主题编辑对话框"""

    def __init__(self, cover_letter: str, email_subject: str = "", parent=None):
        super().__init__(parent)
        self.setWindowTitle("编辑邮件内容")
        self.setMinimumSize(700, 650)

        layout = QVBoxLayout(self)

        # 说明
        info = QLabel("请编辑邮件主题和招聘信内容。编辑完成后点击'确认'发送。")
        info.setStyleSheet("color: #666; padding: 5px;")
        layout.addWidget(info)

        # 邮件主题编辑
        subject_layout = QHBoxLayout()
        subject_label = QLabel("邮件主题：")
        subject_label.setStyleSheet("font-weight: bold;")
        self.subject_edit = QLineEdit()
        self.subject_edit.setText(email_subject)
        self.subject_edit.setStyleSheet("""
            QLineEdit {
                font-family: "Microsoft YaHei", "SimSun", sans-serif;
                font-size: 13px;
                padding: 8px;
                border: 1px solid #ccc;
                border-radius: 4px;
            }
        """)
        subject_layout.addWidget(subject_label)
        subject_layout.addWidget(self.subject_edit)
        layout.addLayout(subject_layout)

        # 分隔线
        line = QLabel()
        line.setFrameShape(QLabel.HLine)
        line.setStyleSheet("background-color: #ddd; margin: 5px 0;")
        line.setFixedHeight(1)
        layout.addWidget(line)

        # 招聘信标签
        letter_label = QLabel("邮件正文（招聘信）：")
        letter_label.setStyleSheet("font-weight: bold; margin-top: 5px;")
        layout.addWidget(letter_label)

        # 编辑框
        self.text_edit = QTextEdit()
        self.text_edit.setPlainText(cover_letter)
        self.text_edit.setStyleSheet("""
            QTextEdit {
                font-family: "Microsoft YaHei", "SimSun", sans-serif;
                font-size: 12px;
                line-height: 1.6;
                padding: 10px;
            }
        """)
        layout.addWidget(self.text_edit)

        # 按钮
        button_box = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Cancel
        )
        button_box.accepted.connect(self.accept)
        button_box.rejected.connect(self.reject)

        # 修改按钮文字
        ok_button = button_box.button(QDialogButtonBox.Ok)
        ok_button.setText("确认发送")
        cancel_button = button_box.button(QDialogButtonBox.Cancel)
        cancel_button.setText("取消")

        layout.addWidget(button_box)

    def get_cover_letter(self) -> str:
        return self.text_edit.toPlainText()

    def get_email_subject(self) -> str:
        return self.subject_edit.text().strip()


# ==================== 工作流控制器 ====================

class ResumeWorkflow:
    """简历工作流控制器"""

    def __init__(self):
        self.jd_parser = JDParser()
        self.resume_customizer = ResumeCustomizer()
        self.cover_letter_gen = CoverLetterGenerator()
        self.email_sender = EmailSender()
        self.progress_callback = None

    def set_progress_callback(self, callback):
        self.progress_callback = callback

    def _update_progress(self, message: str, percent: int):
        if self.progress_callback:
            self.progress_callback(message, percent)

    def validate_setup(self) -> Dict:
        return {
            'kimi_available': self.cover_letter_gen.kimi.available,
            'email_configured': True,
            'errors': []
        }

    def run(self, resume_path: str, jd_text: str, basic_info: BasicInfo = None) -> WorkflowResult:
        """运行完整工作流（不包括发送邮件）"""
        result = WorkflowResult(success=False, message="")
        steps = []

        # 使用基本信息
        info = basic_info or BasicInfo()
        applicant_name = info.name or "求职者"
        education_info = f"{info.school} {info.education} {info.grade}" if info.school else "应届毕业生"

        try:
            # 步骤1: 解析JD
            self._update_progress("正在解析职位描述...", 10)
            jd_info = self.jd_parser.parse(jd_text)
            steps.append(f"1. 解析JD: {jd_info.company_name} - {jd_info.position_name}")
            steps.append(f"   提取邮箱: {jd_info.email or '未找到'}")

            if not jd_info.email:
                result.errors.append("未能从JD中提取到邮箱地址")
                result.message = "缺少邮箱地址"
                return result

            # 步骤2: 生成简历文件名（使用基本信息填充）
            self._update_progress("正在生成简历文件名...", 20)
            resume_filename = self._generate_resume_filename(jd_info, info)
            steps.append(f"2. 简历文件名: {resume_filename}")

            # 步骤3: 定制简历
            self._update_progress("正在定制简历...", 30)
            customized_path, modifications = self.resume_customizer.customize(
                resume_path, jd_info, applicant_name, resume_filename
            )
            result.resume_path = customized_path
            steps.append(f"3. 定制简历完成: {customized_path}")

            # 步骤3.5: 提取简历内容（用于生成个性化招聘信）
            self._update_progress("正在提取简历内容...", 40)
            resume_content = self.resume_customizer.extract_resume_content(resume_path)
            if resume_content:
                steps.append(f"3.5. 简历内容提取完成: {len(resume_content)} 字符")
            else:
                steps.append("3.5. 简历内容提取失败，将使用基本信息生成招聘信")

            # 步骤4: 生成招聘信（使用Kimi AI，结合简历内容）
            self._update_progress("正在使用Kimi AI生成招聘信...", 50)
            cover_letter = self.cover_letter_gen.generate(
                jd_info, applicant_name, education_info, info, resume_content
            )
            result.cover_letter = cover_letter
            steps.append("4. 生成招聘信完成（使用Kimi AI定制）")

            # 步骤5: 智能生成邮件主题（使用基本信息）
            self._update_progress("正在生成邮件主题...", 70)
            email_subject = self._generate_email_subject(jd_info, info)
            steps.append(f"5. 邮件主题: {email_subject}")

            # 完成（不发送邮件，留给GUI处理）
            self._update_progress("准备完成，等待确认...", 80)
            result.success = True
            result.steps_completed = steps
            result.email_recipient = jd_info.email
            result.email_subject = email_subject
            result.match_score = 0.85

        except Exception as e:
            import traceback
            error_detail = traceback.format_exc()
            result.errors.append(str(e))
            result.errors.append(error_detail)
            result.message = f"处理失败: {e}"
            print(f"[错误] 工作流执行失败: {e}")
            print(f"[错误] 详细错误: {error_detail}")

        return result

    def _generate_email_subject(self, jd_info: JDInfo, basic_info: BasicInfo) -> str:
        """智能生成邮件主题 - 使用基本信息自动填充占位符"""
        subject_template = jd_info.email_subject
        applicant_name = basic_info.name or '求职者'

        # 调试输出
        print(f"[邮件主题生成] 原始模板: {subject_template}")
        print(f"[邮件主题生成] 申请人信息: 姓名={basic_info.name}, 学校={basic_info.school}, 专业={basic_info.major}, 电话={basic_info.phone}")

        # 如果JD中没有主题格式，使用Kimi AI生成
        if not subject_template:
            # 尝试使用Kimi生成合适的主题
            if self.cover_letter_gen.kimi.available:
                prompt = f"""根据以下职位信息，生成一个邮件主题（邮件标题），用于投递简历。
要求：
1. 简洁明了，20字以内
2. 包含"应聘"、职位名称
3. 如果有姓名占位符更好
4. 直接输出主题，不要解释

公司：{jd_info.company_name or '某公司'}
职位：{jd_info.position_name or '某职位'}
"""
                try:
                    generated_subject = self.cover_letter_gen.kimi.generate_text(prompt)
                    if generated_subject and len(generated_subject) < 50:
                        subject_template = generated_subject.strip()
                except:
                    pass

        # 如果还是没有，使用默认模板
        if not subject_template:
            subject_template = f"应聘-{jd_info.position_name or '职位'}-姓名"

        # 智能替换占位符（按优先级顺序，先替换复杂的）
        subject = subject_template

        # 替换实习时长相关
        if basic_info.internship_duration:
            subject = subject.replace('实习时长', basic_info.internship_duration)
            subject = subject.replace('【实习时长】', basic_info.internship_duration)
            subject = subject.replace('[实习时长]', basic_info.internship_duration)

        # 替换到岗时间相关
        if basic_info.arrival_time:
            subject = subject.replace('到岗时间', basic_info.arrival_time)
            subject = subject.replace('【到岗时间】', basic_info.arrival_time)
            subject = subject.replace('[到岗时间]', basic_info.arrival_time)
            subject = subject.replace('到岗日期', basic_info.arrival_time)

        # 替换工作模式
        if basic_info.work_mode:
            subject = subject.replace('工作模式', basic_info.work_mode)
            subject = subject.replace('【工作模式】', basic_info.work_mode)
            subject = subject.replace('[工作模式]', basic_info.work_mode)

        # 替换每周工作天数
        if basic_info.work_days_per_week:
            subject = subject.replace('每周天数', basic_info.work_days_per_week)
            subject = subject.replace('【每周天数】', basic_info.work_days_per_week)
            subject = subject.replace('[每周天数]', basic_info.work_days_per_week)
            subject = subject.replace('每周工作天数', basic_info.work_days_per_week)

        # 替换城市
        if basic_info.city:
            subject = subject.replace('城市', basic_info.city)
            subject = subject.replace('【城市】', basic_info.city)
            subject = subject.replace('[城市]', basic_info.city)

        # 替换学校
        if basic_info.school:
            subject = subject.replace('学校', basic_info.school)
            subject = subject.replace('【学校】', basic_info.school)
            subject = subject.replace('[学校]', basic_info.school)

        # 替换专业
        if basic_info.major:
            subject = subject.replace('专业', basic_info.major)
            subject = subject.replace('【专业】', basic_info.major)
            subject = subject.replace('[专业]', basic_info.major)

        # 替换学历
        if basic_info.education:
            subject = subject.replace('学历', basic_info.education)
            subject = subject.replace('【学历】', basic_info.education)
            subject = subject.replace('[学历]', basic_info.education)

        # 替换姓名（多种格式）
        subject = subject.replace('【姓名】', applicant_name)
        subject = subject.replace('[姓名]', applicant_name)
        subject = subject.replace('(姓名)', applicant_name)
        subject = subject.replace('姓名', applicant_name)

        # 替换职位
        if jd_info.position_name:
            subject = subject.replace('【职位】', jd_info.position_name)
            subject = subject.replace('[职位]', jd_info.position_name)
            subject = subject.replace('(职位)', jd_info.position_name)
            subject = subject.replace('职位', jd_info.position_name)

        # 替换公司
        if jd_info.company_name:
            subject = subject.replace('【公司】', jd_info.company_name)
            subject = subject.replace('[公司]', jd_info.company_name)
            subject = subject.replace('(公司)', jd_info.company_name)
            subject = subject.replace('公司', jd_info.company_name)

        # 替换手机号/电话（使用基本信息中的手机号）
        phone = basic_info.phone or '13800138000'
        subject = subject.replace('【手机号】', phone)
        subject = subject.replace('[手机号]', phone)
        subject = subject.replace('(手机号)', phone)
        subject = subject.replace('手机号', phone)
        subject = subject.replace('【电话】', phone)
        subject = subject.replace('[电话]', phone)
        subject = subject.replace('电话', phone)
        subject = subject.replace('【手机】', phone)
        subject = subject.replace('[手机]', phone)
        subject = subject.replace('手机', phone)

        # 清理多余的符号
        subject = subject.replace('--', '-')
        subject = subject.replace('__', '_')
        subject = subject.replace('  ', ' ')
        subject = subject.strip('-_ ')

        print(f"[邮件主题生成] 最终主题: {subject}")

        return subject

    def _generate_resume_filename(self, jd_info: JDInfo, basic_info: BasicInfo) -> str:
        """生成简历文件名 - 使用基本信息自动填充JD中的命名格式"""
        naming_template = jd_info.resume_naming

        # 如果JD中没有命名格式，使用默认模板
        if not naming_template:
            # 使用标准格式：实习生申请-学校-专业-年级-姓名-每周到岗天数-实习时长
            naming_template = "实习生申请-学校-专业-年级-姓名-每周天数-实习时长"

        filename = naming_template
        applicant_name = basic_info.name or '求职者'

        # 替换实习时长相关
        if basic_info.internship_duration:
            filename = filename.replace('实习时长', basic_info.internship_duration)
            filename = filename.replace('【实习时长】', basic_info.internship_duration)
            filename = filename.replace('[实习时长]', basic_info.internship_duration)

        # 替换到岗时间相关
        if basic_info.arrival_time:
            filename = filename.replace('到岗时间', basic_info.arrival_time)
            filename = filename.replace('【到岗时间】', basic_info.arrival_time)
            filename = filename.replace('[到岗时间]', basic_info.arrival_time)
            filename = filename.replace('到岗日期', basic_info.arrival_time)

        # 替换工作模式
        if basic_info.work_mode:
            filename = filename.replace('工作模式', basic_info.work_mode)
            filename = filename.replace('【工作模式】', basic_info.work_mode)
            filename = filename.replace('[工作模式]', basic_info.work_mode)

        # 替换每周工作天数
        if basic_info.work_days_per_week:
            filename = filename.replace('每周天数', basic_info.work_days_per_week)
            filename = filename.replace('【每周天数】', basic_info.work_days_per_week)
            filename = filename.replace('[每周天数]', basic_info.work_days_per_week)

        # 替换城市
        if basic_info.city:
            filename = filename.replace('城市', basic_info.city)
            filename = filename.replace('【城市】', basic_info.city)
            filename = filename.replace('[城市]', basic_info.city)

        # 替换学校
        if basic_info.school:
            filename = filename.replace('学校', basic_info.school)
            filename = filename.replace('【学校】', basic_info.school)
            filename = filename.replace('[学校]', basic_info.school)

        # 替换专业
        if basic_info.major:
            filename = filename.replace('专业', basic_info.major)
            filename = filename.replace('【专业】', basic_info.major)
            filename = filename.replace('[专业]', basic_info.major)

        # 替换学历
        if basic_info.education:
            filename = filename.replace('学历', basic_info.education)
            filename = filename.replace('【学历】', basic_info.education)
            filename = filename.replace('[学历]', basic_info.education)

        # 替换年级
        if basic_info.grade:
            filename = filename.replace('年级', basic_info.grade)
            filename = filename.replace('【年级】', basic_info.grade)
            filename = filename.replace('[年级]', basic_info.grade)

        # 替换姓名（多种格式，先替换带括号的）
        filename = filename.replace('【姓名】', applicant_name)
        filename = filename.replace('[姓名]', applicant_name)
        filename = filename.replace('(姓名)', applicant_name)
        filename = filename.replace('姓名', applicant_name)

        # 替换职位
        if jd_info.position_name:
            filename = filename.replace('【职位】', jd_info.position_name)
            filename = filename.replace('[职位]', jd_info.position_name)
            filename = filename.replace('(职位)', jd_info.position_name)
            filename = filename.replace('职位', jd_info.position_name)

        # 替换公司
        if jd_info.company_name:
            filename = filename.replace('【公司】', jd_info.company_name)
            filename = filename.replace('[公司]', jd_info.company_name)
            filename = filename.replace('(公司)', jd_info.company_name)
            filename = filename.replace('公司', jd_info.company_name)

        # 替换手机号（使用基本信息中的）
        phone = basic_info.phone or '13800138000'
        filename = filename.replace('【手机号】', phone)
        filename = filename.replace('[手机号]', phone)
        filename = filename.replace('(手机号)', phone)
        filename = filename.replace('手机号', phone)
        filename = filename.replace('【电话】', phone)
        filename = filename.replace('[电话]', phone)
        filename = filename.replace('电话', phone)
        filename = filename.replace('【手机】', phone)
        filename = filename.replace('[手机]', phone)
        filename = filename.replace('手机', phone)

        # 清理非法字符（Windows文件名不允许的字符）
        import re
        filename = re.sub(r'[\\/*?:"<>|]', '', filename)
        filename = filename.strip('-_ ')

        # 确保有扩展名
        if not filename.endswith('.docx'):
            filename += '.docx'

        return filename


# ==================== GUI界面 ====================

class DropLabel(QLabel):
    """可拖拽的标签组件"""
    fileDropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setMinimumHeight(120)
        self.setAlignment(Qt.AlignCenter)
        self.setStyleSheet("""
            QLabel {
                background-color: #f5f5f5;
                border: 2px dashed #cccccc;
                border-radius: 8px;
                padding: 20px;
                font-size: 14px;
                color: #666666;
            }
        """)
        self.setText("拖拽简历文件到此处\n或点击选择文件")
        self.setWordWrap(True)
        self._file_path = None

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls:
                file_path = urls[0].toLocalFile()
                if file_path.lower().endswith(('.docx', '.pdf', '.doc')):
                    self.setStyleSheet("""
                        QLabel {
                            background-color: #e3f2fd;
                            border: 2px dashed #2196F3;
                            border-radius: 8px;
                            padding: 20px;
                            font-size: 14px;
                            color: #1976D2;
                        }
                    """)
                    self.setText("释放以选择此文件")
                    event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._reset_style()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            file_path = urls[0].toLocalFile()
            self.set_file(file_path)
            self.fileDropped.emit(file_path)

    def mousePressEvent(self, event):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择简历文件", "",
            "简历文件 (*.docx *.pdf *.doc)"
        )
        if file_path:
            self.set_file(file_path)
            self.fileDropped.emit(file_path)

    def set_file(self, file_path):
        self._file_path = file_path
        self.setStyleSheet("""
            QLabel {
                background-color: #e8f5e9;
                border: 2px solid #4CAF50;
                border-radius: 8px;
                padding: 20px;
                font-size: 14px;
                color: #2e7d32;
            }
        """)
        self.setText(f"已选择: {os.path.basename(file_path)}")

    def _reset_style(self):
        self.setStyleSheet("""
            QLabel {
                background-color: #f5f5f5;
                border: 2px dashed #cccccc;
                border-radius: 8px;
                padding: 20px;
                font-size: 14px;
                color: #666666;
            }
        """)
        if self._file_path:
            self.setText(f"已选择: {os.path.basename(self._file_path)}")
        else:
            self.setText("拖拽简历文件到此处\n或点击选择文件")


class WorkflowThread(QThread):
    """工作流执行线程"""
    progress = pyqtSignal(str, int)
    finished = pyqtSignal(object)
    error = pyqtSignal(str)

    def __init__(self, workflow, resume_path, jd_text, basic_info: BasicInfo = None):
        super().__init__()
        self.workflow = workflow
        self.resume_path = resume_path
        self.jd_text = jd_text
        self.basic_info = basic_info or BasicInfo()

    def run(self):
        try:
            def callback(msg, pct):
                self.progress.emit(msg, pct)

            self.workflow.set_progress_callback(callback)
            result = self.workflow.run(
                resume_path=self.resume_path,
                jd_text=self.jd_text,
                basic_info=self.basic_info
            )
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(str(e))


class MainDialog(QDialog):
    """主对话框"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("JD简历定制工具 - 完整版 v2")
        self.setMinimumSize(800, 750)

        self.workflow = ResumeWorkflow()
        self.workflow_thread = None
        self.current_result = None
        self.current_jd_info = None

        # 加载基本信息
        self.basic_info = ConfigManager.load_basic_info()

        self.init_ui()

        # 检查是否需要填写基本信息
        self.check_basic_info()

    def check_basic_info(self):
        """检查并提示填写基本信息"""
        if not self.basic_info.name or not self.basic_info.phone:
            reply = QMessageBox.question(
                self,
                "欢迎使用",
                "首次使用请填写基本信息，这些信息将用于：\n"
                "• 自动填充简历命名中的占位符\n"
                "• 自动填充邮件主题中的占位符\n"
                "• 生成个性化的招聘信\n\n"
                "是否立即填写？",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self.edit_basic_info()

    def edit_basic_info(self):
        """编辑基本信息"""
        print("[DEBUG] Opening BasicInfoDialog")
        dialog = BasicInfoDialog(self.basic_info, self)
        result = dialog.exec_()
        print(f"[DEBUG] Dialog closed with result: {result}, Accepted={QDialog.Accepted}")
        if result == QDialog.Accepted:
            self.basic_info = dialog.basic_info
            print(f"[DEBUG] Updated basic_info: {self.basic_info.name}, {self.basic_info.phone}")
            self.update_basic_info_display()
            print("[DEBUG] Display updated")
        else:
            print("[DEBUG] Dialog rejected or closed without saving")

    def update_basic_info_display(self):
        """更新基本信息显示"""
        if self.basic_info.name:
            info_text = f"👤 {self.basic_info.name}"
            if self.basic_info.phone:
                info_text += f" | 📱 {self.basic_info.phone}"
            if self.basic_info.internship_duration:
                info_text += f" | ⏱️ {self.basic_info.internship_duration}"
            if self.basic_info.arrival_time:
                info_text += f" | 🚀 {self.basic_info.arrival_time}"
            if self.basic_info.work_mode:
                info_text += f" | 💼 {self.basic_info.work_mode}"
            self.basic_info_label.setText(info_text)
            self.basic_info_label.setStyleSheet("color: #28a745; padding: 5px; font-weight: bold;")
        else:
            self.basic_info_label.setText("⚠️ 未填写基本信息 - 点击右侧按钮填写")
            self.basic_info_label.setStyleSheet("color: #ff6b6b; padding: 5px;")

    def init_ui(self):
        layout = QVBoxLayout(self)

        # 说明
        info_label = QLabel("此工具将使用Kimi AI根据JD定制招聘信，并自动发送邮件。\n请确保JD中包含邮箱地址、邮件主题格式和简历命名要求。")
        info_label.setStyleSheet("color: #666; padding: 10px;")
        layout.addWidget(info_label)

        # API状态
        self.kimi_client = KimiClient()
        if self.kimi_client.available:
            api_status = "✅ Kimi AI 已就绪"
            api_color = "green"
        else:
            api_status = "⚠️ Kimi AI 不可用（将使用默认模板）"
            api_color = "orange"
        api_label = QLabel(f"状态: {api_status}")
        api_label.setStyleSheet(f"color: {api_color}; font-weight: bold; padding: 5px;")
        layout.addWidget(api_label)

        # 基本信息区域
        basic_info_group = QGroupBox("0. 基本信息（用于自动填充JD中的占位符）")
        basic_info_layout = QHBoxLayout()

        self.basic_info_label = QLabel("⚠️ 未填写基本信息 - 请先填写")
        self.basic_info_label.setStyleSheet("color: #ff6b6b; padding: 5px;")
        basic_info_layout.addWidget(self.basic_info_label, stretch=1)

        self.edit_info_btn = QPushButton("✏️ 编辑基本信息")
        self.edit_info_btn.setStyleSheet("""
            QPushButton {
                background-color: #17a2b8;
                color: white;
                padding: 5px 15px;
                border-radius: 4px;
            }
            QPushButton:hover {
                background-color: #138496;
            }
        """)
        self.edit_info_btn.clicked.connect(self.edit_basic_info)
        basic_info_layout.addWidget(self.edit_info_btn)

        basic_info_group.setLayout(basic_info_layout)
        layout.addWidget(basic_info_group)

        # 更新显示
        self.update_basic_info_display()

        # 简历选择
        resume_group = QGroupBox("1. 选择简历（拖拽文件到下方区域或点击选择）")
        resume_layout = QVBoxLayout()

        self.drop_label = DropLabel()
        self.drop_label.fileDropped.connect(self.on_file_dropped)
        resume_layout.addWidget(self.drop_label)

        self.resume_path_edit = QLineEdit()
        self.resume_path_edit.setPlaceholderText("简历文件路径将显示在这里")
        self.resume_path_edit.setReadOnly(True)
        resume_layout.addWidget(self.resume_path_edit)

        resume_group.setLayout(resume_layout)
        layout.addWidget(resume_group)

        # JD输入
        jd_group = QGroupBox("2. 输入职位描述(JD)")
        jd_layout = QVBoxLayout()
        jd_layout.addWidget(QLabel("粘贴完整的JD文本（请确保包含邮箱、邮件主题格式、简历命名格式）:"))
        self.jd_text_edit = QTextEdit()
        self.jd_text_edit.setPlaceholderText(
            "示例格式:\n"
            "公司：京东科技\n"
            "职位：Python开发工程师\n"
            "...\n"
            "简历请发送至：hr@jd.com\n"
            "邮件主题格式：应聘Python开发工程师-姓名\n"
            "简历命名格式：姓名-应聘职位-手机号"
        )
        self.jd_text_edit.setMaximumHeight(250)
        jd_layout.addWidget(self.jd_text_edit)

        self.jd_check_btn = QPushButton("检查JD信息")
        self.jd_check_btn.clicked.connect(self.check_jd_info)
        jd_layout.addWidget(self.jd_check_btn)

        self.jd_info_label = QLabel("")
        self.jd_info_label.setStyleSheet("color: #007acc; padding: 5px;")
        jd_layout.addWidget(self.jd_info_label)

        jd_group.setLayout(jd_layout)
        layout.addWidget(jd_group)

        # 申请人信息（从基本信息预填充，可修改）
        applicant_group = QGroupBox("3. 申请人信息（已从基本信息自动填充，可直接修改）")
        applicant_layout = QFormLayout()

        self.applicant_name_edit = QLineEdit()
        self.applicant_name_edit.setPlaceholderText("你的姓名")
        if self.basic_info.name:
            self.applicant_name_edit.setText(self.basic_info.name)
        applicant_layout.addRow("姓名:", self.applicant_name_edit)

        self.education_edit = QLineEdit()
        self.education_edit.setPlaceholderText("如：北京大学计算机专业硕士研究生")
        # 自动组合教育背景信息
        if self.basic_info.school or self.basic_info.education:
            edu_text = f"{self.basic_info.school} {self.basic_info.education} {self.basic_info.grade}".strip()
            self.education_edit.setText(edu_text)
        applicant_layout.addRow("教育背景:", self.education_edit)

        applicant_group.setLayout(applicant_layout)
        layout.addWidget(applicant_group)

        # 进度
        progress_group = QGroupBox("处理进度")
        progress_layout = QVBoxLayout()
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        progress_layout.addWidget(self.progress_bar)
        self.progress_label = QLabel("就绪")
        progress_layout.addWidget(self.progress_label)
        progress_group.setLayout(progress_layout)
        layout.addWidget(progress_group)

        # 日志
        log_group = QGroupBox("处理日志")
        log_layout = QVBoxLayout()
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setMaximumHeight(150)
        log_layout.addWidget(self.log_text)
        log_group.setLayout(log_layout)
        layout.addWidget(log_group)

        # 按钮
        button_layout = QHBoxLayout()

        self.start_btn = QPushButton("开始处理")
        self.start_btn.setStyleSheet("""
            QPushButton {
                background-color: #007acc;
                color: white;
                padding: 10px 20px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #005fa3; }
            QPushButton:disabled { background-color: #ccc; }
        """)
        self.start_btn.clicked.connect(self.start_workflow)
        button_layout.addWidget(self.start_btn)

        self.close_btn = QPushButton("关闭")
        self.close_btn.clicked.connect(self.close)
        button_layout.addWidget(self.close_btn)

        layout.addLayout(button_layout)

    def log(self, message: str):
        self.log_text.append(message)

    def on_file_dropped(self, file_path: str):
        self.resume_path_edit.setText(file_path)
        self.log(f"已选择简历: {file_path}")

    def check_jd_info(self):
        jd_text = self.jd_text_edit.toPlainText().strip()

        if not jd_text:
            QMessageBox.warning(self, "提示", "请先输入JD文本")
            return

        try:
            jd_info = self.workflow.jd_parser.parse(jd_text)
            self.current_jd_info = jd_info

            info_text = f"公司: {jd_info.company_name} | 职位: {jd_info.position_name} | 邮箱: {jd_info.email or '未找到'} | 主题: {jd_info.email_subject or '未找到'} | 命名: {jd_info.resume_naming or '未找到'}"
            self.jd_info_label.setText(info_text)

            if not jd_info.email:
                QMessageBox.warning(self, "JD信息不完整", "未找到邮箱地址！")
            else:
                QMessageBox.information(self, "JD信息", f"已找到邮箱: {jd_info.email}")

        except Exception as e:
            QMessageBox.critical(self, "错误", f"解析JD失败: {e}")

    def start_workflow(self):
        resume_path = self.resume_path_edit.text().strip()
        jd_text = self.jd_text_edit.toPlainText().strip()
        applicant_name = self.applicant_name_edit.text().strip()
        education_info = self.education_edit.text().strip() or "应届毕业生"

        if not resume_path:
            QMessageBox.warning(self, "提示", "请选择简历文件")
            return

        if not os.path.exists(resume_path):
            QMessageBox.warning(self, "提示", "简历文件不存在")
            return

        if not jd_text:
            QMessageBox.warning(self, "提示", "请输入JD文本")
            return

        # 检查是否填写了基本信息
        if not self.basic_info.name or not self.basic_info.phone:
            reply = QMessageBox.question(
                self,
                "提示",
                "尚未填写基本信息，这些信息用于自动填充JD中的占位符。\n是否立即填写？",
                QMessageBox.Yes | QMessageBox.No
            )
            if reply == QMessageBox.Yes:
                self.edit_basic_info()
                return

        # 更新基本信息（用户可能在输入框中修改了）
        self.basic_info.name = self.applicant_name_edit.text().strip() or self.basic_info.name
        # 教育背景从输入框更新
        edu_text = self.education_edit.text().strip()
        if edu_text and edu_text != f"{self.basic_info.school} {self.basic_info.education} {self.basic_info.grade}".strip():
            # 如果用户修改了教育背景，尝试解析
            parts = edu_text.split()
            if len(parts) >= 1:
                self.basic_info.school = parts[0]
            if len(parts) >= 2:
                self.basic_info.education = parts[1]
            if len(parts) >= 3:
                self.basic_info.grade = parts[2]

        # 解析JD
        jd_info = self.workflow.jd_parser.parse(jd_text)
        if not jd_info.email:
            QMessageBox.warning(self, "错误", "未能从JD中提取到邮箱地址")
            return

        self.current_jd_info = jd_info
        self.start_btn.setEnabled(False)
        self.log_text.clear()

        # 启动工作流线程（传递基本信息）
        self.workflow_thread = WorkflowThread(
            self.workflow, resume_path, jd_text, self.basic_info
        )
        self.workflow_thread.progress.connect(self.update_progress)
        self.workflow_thread.finished.connect(self.workflow_finished)
        self.workflow_thread.error.connect(self.workflow_error)

        self.log("开始处理...")
        self.workflow_thread.start()

    def update_progress(self, message: str, percent: int):
        self.progress_label.setText(message)
        self.progress_bar.setValue(percent)
        self.log(message)

    def workflow_finished(self, result):
        self.current_result = result

        if not result.success:
            self.start_btn.setEnabled(True)
            self.progress_bar.setValue(0)
            self.progress_label.setText("失败")
            QMessageBox.critical(self, "失败", f"处理失败: {result.message}")
            return

        # 显示招聘信编辑对话框（支持编辑主题和正文）
        edit_dialog = CoverLetterEditDialog(result.cover_letter, result.email_subject, self)

        if edit_dialog.exec_() == QDialog.Accepted:
            # 用户确认发送
            edited_cover_letter = edit_dialog.get_cover_letter()
            edited_subject = edit_dialog.get_email_subject()
            self.send_email(edited_cover_letter, edited_subject)
        else:
            # 用户取消
            self.start_btn.setEnabled(True)
            self.log("用户取消发送")
            QMessageBox.information(self, "已取消", "邮件未发送。你可以修改信息后重新处理。")

    def send_email(self, cover_letter: str, email_subject: str = None):
        """发送邮件"""
        if not self.current_result or not self.current_jd_info:
            return

        # 使用编辑后的主题或默认主题
        subject = email_subject if email_subject else self.current_result.email_subject

        # 验证附件文件
        resume_path = self.current_result.resume_path
        self.log(f"准备发送邮件...")
        self.log(f"邮件主题: {subject}")
        self.log(f"简历路径: {resume_path}")

        if not resume_path:
            QMessageBox.critical(self, "错误", "简历路径为空！")
            self.start_btn.setEnabled(True)
            return

        if not os.path.exists(resume_path):
            QMessageBox.critical(self, "错误", f"简历文件不存在:\n{resume_path}")
            self.start_btn.setEnabled(True)
            return

        # 检查文件大小
        file_size = os.path.getsize(resume_path)
        self.log(f"简历文件大小: {file_size / 1024:.1f} KB")

        if file_size == 0:
            QMessageBox.critical(self, "错误", "简历文件大小为0，可能已损坏！")
            self.start_btn.setEnabled(True)
            return

        self.log("正在发送邮件...")
        self.progress_label.setText("正在发送邮件...")

        success, error_msg = self.workflow.email_sender.send_email(
            recipient_email=self.current_jd_info.email,
            subject=subject,
            body=cover_letter,
            attachments=[resume_path]
        )

        self.start_btn.setEnabled(True)

        if success:
            self.progress_bar.setValue(100)
            self.progress_label.setText("完成！")

            msg = f"""<h3>邮件发送成功！</h3>
            <p><b>收件人：</b>{self.current_jd_info.email}</p>
            <p><b>主题：</b>{subject}</p>
            <p><b>简历：</b>{self.current_result.resume_path}</p>
            <p><b>招聘信已作为邮件正文发送</b></p>
            """
            QMessageBox.information(self, "成功", msg)
        else:
            self.progress_bar.setValue(0)
            self.progress_label.setText("发送失败")
            QMessageBox.critical(self, "失败", f"邮件发送失败：{error_msg}")

    def workflow_error(self, error_msg: str):
        self.start_btn.setEnabled(True)
        self.progress_bar.setValue(0)
        self.progress_label.setText("错误")
        self.log(f"错误: {error_msg}")
        QMessageBox.critical(self, "错误", f"处理过程中发生错误:\n{error_msg}")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("JD简历定制工具 v2")

    dialog = MainDialog()
    dialog.show()

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
