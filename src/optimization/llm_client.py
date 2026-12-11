import os,json,re,urllib.request,urllib.error,socket

class LLMError(Exception):
    def __init__(self,kind,msg): self.kind=kind; super().__init__(msg)

def load_env(path, *, prefer_key=False):
    from pathlib import Path
    p=Path(path)
    if not p.is_file(): return
    credentials = {}
    for line in p.read_text(encoding='utf-8-sig').splitlines():
        line=line.strip()
        if line and not line.startswith('#') and '=' in line:
            k,v=line.split('=',1)
            key = k.strip().removeprefix('export ').strip()
            value = v.strip().strip('"\'')
            if prefer_key and key in ('LLM_API_KEY', 'DEEPSEEK_API_KEY') and value:
                credentials[key] = value
            elif key and value and not os.environ.get(key):
                os.environ[key] = value
    selected = credentials.get('DEEPSEEK_API_KEY') or credentials.get('LLM_API_KEY')
    if selected:
        os.environ['DEEPSEEK_API_KEY'] = selected
        os.environ['LLM_API_KEY'] = selected

def generate(prompt,max_tokens=4096,temperature=0.5,timeout=None):
    key=os.environ.get('DEEPSEEK_API_KEY') or os.environ.get('LLM_API_KEY')
    base=os.environ.get('DEEPSEEK_BASE_URL') or os.environ.get('LLM_BASE_URL') or 'https://api.deepseek.com'
    model=os.environ.get('DEEPSEEK_MODEL') or os.environ.get('LLM_MODEL')
    if not key or not model: raise LLMError('missing_api_config','Set DEEPSEEK_API_KEY and DEEPSEEK_MODEL (course model).')
    timeout = timeout if timeout is not None else float(os.environ.get('LLM_TIMEOUT_SECONDS', '180'))
    url=base.rstrip('/'); url=url if url.endswith('/chat/completions') else url+'/chat/completions'
    body={'model':model,'messages':[{'role':'system','content':'You are an expert RTL synthesis optimization engineer. Return a complete RTL implementation as JSON.'},{'role':'user','content':prompt}],'max_tokens':max_tokens,'temperature':temperature,'response_format':{'type':'json_object'}}
    effort = os.environ.get('DEEPSEEK_REASONING_EFFORT')
    if effort:
        body['reasoning_effort'] = effort
    req=urllib.request.Request(url,data=json.dumps(body).encode(),headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},method='POST')
    try:
        with urllib.request.urlopen(req,timeout=timeout) as resp: data=json.load(resp)
    except urllib.error.HTTPError as e: raise LLMError('api_http_error',f'HTTP {e.code}') from e
    except (TimeoutError,socket.timeout) as e: raise LLMError('api_timeout','API request timed out') from e
    except (urllib.error.URLError,OSError,ValueError) as e: raise LLMError('api_error',str(e)[:500]) from e
    usage=data.get('usage') or {}
    try:
        choice=data['choices'][0]; text=choice['message']['content']; text=re.sub(r'^```(?:json)?\s*|\s*```$','',text.strip()); obj,_=json.JSONDecoder(strict=False).raw_decode(text)
        if (choice.get('finish_reason') == 'length' or not isinstance(obj, dict)
                or not isinstance(obj.get('rtl'), str) or not obj['rtl'].strip()):
            raise ValueError('empty/truncated RTL')
        obj['provider_model'] = data.get('model') or model
        return obj,usage
    except (KeyError,IndexError,TypeError,ValueError) as e:
        err=LLMError('output_format',str(e)); err.usage=usage; raise err from e
