(() => {
  const VIEWS = ['overview', 'knowledge', 'chat', 'sources', 'settings'];
  const current = () => document.body.dataset.view || 'overview';

  function markNav() {
    document.querySelectorAll('.nav-item').forEach((item) => {
      const active = item.dataset.nav === current();
      if (item.classList.contains('active') !== active) item.classList.toggle('active', active);
      if (active) item.setAttribute('aria-current', 'page');
      else item.removeAttribute('aria-current');
    });
  }

  function scrollChat() {
    const log = document.getElementById('chat-log');
    if (log) log.scrollTop = log.scrollHeight;
  }

  function show(view, push) {
    if (!VIEWS.includes(view)) view = 'overview';
    document.body.dataset.view = view;
    document.body.classList.remove('menu-open');
    if (push && location.hash !== '#' + view) history.pushState(null, '', '#' + view);
    markNav();
    window.scrollTo(0, 0);
    if (view === 'chat') requestAnimationFrame(scrollChat);
  }

  async function copy(button) {
    const text = button.closest('.bubble').dataset.text;
    try {
      await navigator.clipboard.writeText(text);
    } catch (error) { // non-secure origins have no clipboard API
      const area = document.createElement('textarea');
      area.value = text;
      document.body.appendChild(area);
      area.select();
      document.execCommand('copy');
      area.remove();
    }
    const label = button.querySelector('span');
    label.textContent = 'Copied';
    setTimeout(() => { label.textContent = 'Copy'; }, 1600);
  }

  document.addEventListener('click', (event) => {
    const target = (selector) => event.target.closest && event.target.closest(selector);
    let el;
    if ((el = target('[data-nav]'))) show(el.dataset.nav, true);
    else if (target('[data-menu]')) document.body.classList.toggle('menu-open');
    else if (target('[data-menu-close]')) document.body.classList.remove('menu-open');
    else if ((el = target('[data-copy]'))) copy(el);
    else if ((el = target('[data-source]'))) {
      show('sources', true);
      const cards = el.dataset.source.split(',')
        .map((rank) => document.getElementById('source-' + rank)).filter(Boolean);
      cards.forEach((card) => { card.open = true; card.classList.add('flash'); });
      if (cards[0]) setTimeout(() => cards[0].scrollIntoView({block: 'center', behavior: 'smooth'}), 60);
    } else if ((el = target('[data-details]'))) {
      document.querySelectorAll('details.source').forEach((card) => {
        card.open = el.dataset.details === 'open';
      });
    }
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') document.body.classList.remove('menu-open');
  });
  window.addEventListener('popstate', () => show(location.hash.slice(1), false));

  function start() {
    // The design is light only, whatever the system theme is.
    const keepLight = () => {
      [document.documentElement, document.body, document.querySelector('.gradio-container')]
        .forEach((node) => { if (node && node.classList.contains('dark')) node.classList.remove('dark'); });
    };
    show(location.hash.slice(1), false);
    keepLight();
    let chatSize = 0;
    new MutationObserver(() => {
      keepLight();
      markNav();
      const log = document.getElementById('chat-log');
      if (log && log.textContent.length !== chatSize) {
        chatSize = log.textContent.length;
        requestAnimationFrame(scrollChat);
      }
    }).observe(document.documentElement, {
      childList: true, subtree: true, attributes: true, attributeFilter: ['class'],
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start);
  else start();
})();
