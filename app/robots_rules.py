"""合并重复 User-agent 组，防止 Allow: / 吞掉后续 Disallow。"""
from collections import defaultdict
import re
from urllib.parse import urlsplit,quote
from urllib.robotparser import RobotFileParser


class PublicRobotRules(RobotFileParser):
    """Longest-match rules with '*' / '$', merged groups and case-sensitive paths."""
    def parse(self,lines):
        lines=list(lines);super().parse(lines);self.groups=[];agents=[];rules=[]
        def flush():
            if agents:self.groups.append((list(agents),list(rules)))
        for raw in lines:
            value=raw.split('#',1)[0].strip()
            if not value:
                if rules:flush();agents=[];rules=[]
                continue
            if ':' not in value:continue
            key,item=(p.strip() for p in value.split(':',1));key=key.lower()
            if key=='user-agent':
                if rules:flush();agents=[];rules=[]
                agents.append(item.lower())
            elif agents and key in {'allow','disallow'} and item:rules.append((item,key=='allow'))
        flush()
    @staticmethod
    def normalize(value):
        value=quote(value,safe="/%*?$&=:+,;@!~'()-._")
        return re.sub(r'%([0-9a-fA-F]{2})',lambda m:chr(int(m[1],16)) if chr(int(m[1],16)) in 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~' else '%'+m[1].upper(),value)
    def can_fetch(self,useragent,url):
        if self.disallow_all:return False
        if self.allow_all:return True
        agent=useragent.lower();rank=-1;selected=[]
        for agents,rules in getattr(self,'groups',[]):
            score=max((0 if a=='*' else len(a) for a in agents if a=='*' or a in agent),default=-1)
            if score>rank:rank=score;selected=list(rules)
            elif score==rank and score>=0:selected+=rules
        p=urlsplit(url);path=self.normalize((p.path or '/')+('?' +p.query if p.query else ''))
        matches=[]
        for pattern,allow in selected:
            pattern=self.normalize(pattern);end=pattern.endswith('$');pattern=pattern[:-1] if end else pattern
            regex='^'+'.*'.join(re.escape(part) for part in pattern.split('*'))+('$' if end else '')
            if re.search(regex,path):matches.append((len(pattern.replace('*','')),allow))
        return max(matches,default=(0,True))[1]


def merged_robot_lines(text):
    rules=defaultdict(list);agents=[];directives=[]
    def flush():
        for agent in agents:rules[agent].extend(directives)
    for raw in text.lstrip('\ufeff').splitlines():
        value=raw.split('#',1)[0].strip()
        if not value:
            if directives:flush();agents=[];directives=[]
            continue
        if ':' not in value:continue
        key,item=(p.strip() for p in value.split(':',1));key=key.lower()
        if key=='user-agent':
            if directives:flush();agents=[];directives=[]
            agents.append(item.lower())
        elif agents and key in {'allow','disallow','crawl-delay','request-rate'}:directives.append((key,item))
    flush();result=[]
    for agent,items in sorted(rules.items(),key=lambda pair:(pair[0]=='*',-len(pair[0]))):
        result.append('User-agent: '+agent)
        permissions=[p for p in items if p[0] in {'allow','disallow'}]
        permissions.sort(key=lambda p:(-len(p[1]),p[0]!='allow'))
        for key,value in [*permissions,*[p for p in items if p[0] not in {'allow','disallow'}]]:result.append(key+': '+value)
        result.append('')
    return result
