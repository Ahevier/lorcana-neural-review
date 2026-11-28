"""Dependency-free HTTP client for a single scoped AI room. No policy is supplied."""
import json
from urllib.parse import urlsplit, parse_qs
from urllib.request import Request, urlopen
from urllib.error import HTTPError


class RoomClient:
    def __init__(self, play_link):
        url=urlsplit(play_link)
        if url.scheme not in {'http','https'} or not url.netloc:
            raise ValueError('Use the complete private play link.')
        self.base=url.scheme+'://'+url.netloc
        self.token=parse_qs(url.fragment).get('token',[''])[0]
        if not self.token: raise ValueError('The play link needs its #token fragment.')

    def request(self, path, payload=None):
        if path not in {'state','catalog','rules','mulligan','action','advance'}:
            raise ValueError('Unsupported room operation.')
        headers={'Authorization':'Bearer '+self.token}
        body=None
        if payload is not None:
            headers['Content-Type']='application/json';body=json.dumps(payload).encode()
        request=Request(self.base+'/agent/'+path,data=body,headers=headers)
        try:
            with urlopen(request,timeout=30) as response:
                data=response.read().decode()
                return data if path=='rules' else json.loads(data)
        except HTTPError as exc:
            try: message=json.loads(exc.read()).get('error','Room request failed.')
            except (ValueError,UnicodeError): message='Room request failed.'
            raise RuntimeError(f'{exc.code}: {message}') from None

    def state(self): return self.request('state')
    def mulligan(self, revision, indices=()): return self.request('mulligan',{'revision':revision,'indices':list(indices)})
    def act(self, revision, action): return self.request('action',{'revision':revision,'action':action})
    def advance(self, revision): return self.request('advance',{'revision':revision})
