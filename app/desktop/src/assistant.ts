type Request = <T>(method: string, params?: Record<string, unknown>) => Promise<T>;
type Status = { configured: boolean; connected: boolean; name: string; model: string; config?: Record<string, string> };
type Flow = { flow: string; user_code: string; verification_uri: string; interval: number };

export function setupAssistant(request: Request) {
  const template = document.getElementById('assistantSettingsTemplate') as HTMLTemplateElement;
  document.getElementById('settingsView')!.append(template.content.cloneNode(true));
  const get = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
  const form = get<HTMLFormElement>('assistantSettings');
  const status = get('assistantConnectionStatus');
  const instructions = get('assistantLoginInstructions');
  let flow: Flow | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let generation = 0;
  let pending = false;
  const showError = (error: unknown) => { status.textContent = error instanceof Error ? error.message : String(error); };
  const render = (value: Status) => {
    status.textContent = value.connected ? `Connected to ${value.name} (${value.model})` : value.configured ? 'Connection saved. Sign in to start chatting.' : 'Configure a provider to enable chat.';
    get<HTMLButtonElement>('assistantSignIn').disabled = !value.configured || pending;
    if (value.config) for (const [name, valueText] of Object.entries(value.config)) {
      const field = form.elements.namedItem(name) as HTMLInputElement | null;
      if (field) field.value = valueText;
    }
  };
  const cancel = () => { generation++; clearTimeout(timer); flow = null; instructions.hidden = true; };
  const poll = async (version: number) => {
    if (!flow || generation !== version) return;
    try {
      const result = await request<Status & {pending?: boolean; interval?: number}>('assistant_poll', {flow:flow.flow});
      if (generation !== version) return;
      if (result.pending) timer = setTimeout(() => void poll(version), (result.interval || 5) * 1000);
      else { cancel(); render(result); }
    } catch (error) { if (generation === version) { cancel(); showError(error); } }
  };
  form.onsubmit = event => {
    event.preventDefault();
    if (pending) return;
    cancel(); pending = true;
    const config = Object.fromEntries(new FormData(form).entries());
    void request<Status>('assistant_configure', config).then(render).catch(showError).finally(() => { pending = false; get<HTMLButtonElement>('assistantSignIn').disabled = false; });
  };
  get('assistantSignIn').onclick = () => {
    if (pending) return;
    cancel(); pending = true; get<HTMLButtonElement>('assistantSignIn').disabled = true;
    const version = generation;
    status.textContent = 'Starting secure sign-in…';
    void request<Flow>('assistant_login').then(value => {
      if (generation !== version) return;
      flow = value; instructions.hidden = false;
      get('assistantUserCode').textContent = value.user_code;
      get('assistantLoginUrl').textContent = value.verification_uri;
      status.textContent = 'Complete sign-in in your browser. Waiting for authorization…';
      timer = setTimeout(() => void poll(version), value.interval * 1000);
    }).catch(showError).finally(() => { pending = false; get<HTMLButtonElement>('assistantSignIn').disabled = false; });
  };
  get('assistantOpenLogin').onclick = () => { if (flow) void request('assistant_open_login',{flow:flow.flow}).catch(showError); };
  get('assistantSignOut').onclick = () => { cancel(); void request<Status>('assistant_logout').then(render).catch(showError); };
  void request<Status>('assistant_status').then(render).catch(showError);
}
