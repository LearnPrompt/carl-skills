"""Conservative display-only cleanup for Chinese voice transcription spacing."""
import re

CJK = r'\u3400-\u9fff'

def clean_spacing(text):
    # Structural media labels include exact original filenames, so keep them verbatim.
    if re.search(r'【(?:视频|音频) \d+｜', text):
        return text
    text = re.sub(rf'(?<=[{CJK}])[ \t\u00a0]+(?=[A-Za-z0-9])', '', text)
    text = re.sub(rf'(?<=[A-Za-z0-9])[ \t\u00a0]+(?=[{CJK}])', '', text)
    text = re.sub(r'(?<=[，。；：！？（])[ \t\u00a0]+(?=[A-Za-z0-9])', '', text)
    text = re.sub(r'(?<=[A-Za-z0-9])[ \t\u00a0]+(?=[，。；：！？）])', '', text)
    text = re.sub(r'(?<![A-Za-z0-9])(GPT(?:-?Image)?|Opus|Claude|Fable|Seedance|DeepSeek|Image)[ \t]+(?=\d)', r'\1', text, flags=re.I)
    text = re.sub(r'(?<=\d)[ \t]+(?=(?:Sol|ASTRA)(?![A-Za-z]))', '', text, flags=re.I)
    text = re.sub(r'(?<=\d)[ \t]+(?=(?:px|fps|[KMGT]i?B|ms|%)(?![A-Za-z]))', '', text, flags=re.I)
    text = re.sub(r'(?<=\d)[ \t]+(?=×)|(?<=×)[ \t]+(?=\d)', '', text)
    text = re.sub(r'(?<=\.)[ \t]+(?=(?:com|cn|net|org|ai|news)(?:[/.\s]|$))', '', text, flags=re.I)
    text = re.sub(r'(?<=[A-Za-z0-9])[ \t]+(?=\.(?:com|cn|net|org|ai|news)(?=[/.\s\u3400-\u9fff]|$))', '', text, flags=re.I)
    return text

def normalize_dom(soup):
    changes=[]
    for node in list(soup.find_all(string=True)):
        if any(parent.name in ('code','pre','script','style') for parent in node.parents):
            continue
        old=str(node); new=clean_spacing(old)
        if old != new:
            node.replace_with(new); changes.append({'before':old,'after':new})
    return changes
