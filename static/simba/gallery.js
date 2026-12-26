/* Presentation helpers only. Flask remains the source of truth. */
'use strict';
function calculate(qtyBox) {
  const scope = qtyBox.closest('fieldset') || qtyBox.closest('form');
  if (!scope) return;
  const price = scope.querySelector('[name="price"]'), total = scope.querySelector('[name="total_price"]');
  if (!price || !total) return;
  const quantity = Number(qtyBox.value), unit = Number(price.value);
  total.value = Number.isFinite(quantity) && Number.isFinite(unit) ? (quantity * unit).toFixed(2) : '';
}
function previewImage(input, previewId) {
  const image = document.getElementById(previewId);
  if (!image || !input.files || !input.files[0]) return;
  if (image.dataset.previewUrl) URL.revokeObjectURL(image.dataset.previewUrl);
  const url = URL.createObjectURL(input.files[0]);
  image.src = url;
  image.dataset.previewUrl = url;
  image.hidden = false;
  image.style.display = 'block';
}
document.addEventListener('DOMContentLoaded', () => {
  document.documentElement.classList.add('js-ready');
  document.querySelectorAll('[data-year]').forEach(el => el.textContent = new Date().getFullYear());
  const menu = document.querySelector('.menu-toggle'), nav = document.getElementById('nav');
  if (menu && nav) menu.addEventListener('click', () => {
    const open = nav.classList.toggle('open');
    menu.setAttribute('aria-expanded', String(open));
  });
  document.querySelectorAll('[name="quantity"]').forEach(calculate);
  document.querySelectorAll('[data-preview]').forEach(input => input.addEventListener('change', () => previewImage(input, input.dataset.preview)));
  document.querySelectorAll('img').forEach(img => {
    if (!img.closest('.media') && !img.classList.contains('brand-logo')) return;
    const missing = () => img.classList.add('media-unavailable');
    img.addEventListener('error', missing);
    img.addEventListener('load', () => img.classList.remove('media-unavailable'));
    if (img.complete && !img.naturalWidth) missing();
  });
  document.querySelectorAll('.notice').forEach(notice => {
    const msg = notice.querySelector('.notice-text')?.textContent.trim().toLowerCase() || '';
    // Original get_flashed_messages() provides no categories. Only infer styling from clear keywords.
    let kind = 'info';
    if (/\b(not\s+(?:yet\s+)?(?:paid|complete(?:d)?|verified|successful|successfully|added|updated|deleted|saved)|fail(?:ed|ure)?|error|invalid|denied|not found|unsuccessful|declined|unable|incorrect|not successful|not added|not updated|not deleted|no data|no product)\b/.test(msg)) kind = 'error';
    else if (/\b(warning|pending|waiting|incomplete|try again|already|please|missing|required)\b/.test(msg)) kind = 'warning';
    else if (/\b(success(?:ful|fully)?|completed|added|updated|deleted|removed|paid|saved)\b/.test(msg)) kind = 'success';
    notice.dataset.kind = kind;
    const icon = notice.querySelector('.notice-icon');
    if (icon) icon.textContent = kind === 'success' ? '✓' : kind === 'error' ? '!' : kind === 'warning' ? '!' : 'i';
    notice.querySelector('.notice-close')?.addEventListener('click', () => notice.hidden = true);
  });
  document.querySelectorAll('.status').forEach(el => el.dataset.status = el.textContent.trim().toLowerCase());
  document.querySelectorAll('[data-confirm]').forEach(button => {
    button.addEventListener('click', event => { if (!window.confirm(button.dataset.confirm)) event.preventDefault(); });
  });
  document.querySelectorAll('[data-google-login]').forEach(link => link.addEventListener('click', event => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const now = new Date();
    const params = new URLSearchParams({ local_time: now.toLocaleString(), timezone: Intl.DateTimeFormat().resolvedOptions().timeZone });
    window.location.href = '/login?' + params.toString();
  }));
  // Client filters the products Flask already supplied; no secondary product requests.
  const list = document.querySelector('#shop-grid'), search = document.querySelector('#shop-search'), category = document.querySelector('#shop-category');
  if (list && search && category) {
    const queryCategory = new URLSearchParams(window.location.search).get('category');
    if ([...category.options].some(option => option.value === queryCategory)) category.value = queryCategory;
    const normalize = value => value.toLowerCase().trim().replace('jewelry','jewellery').replace(/carvings$/,'carving').replace(/paintings$/,'painting');
    const filter = () => {
      const q = normalize(search.value), chosen = normalize(category.value);
      let count = 0;
      list.querySelectorAll('.product-card').forEach(card => {
        const itemCategory = normalize(card.querySelector('[data-category]')?.textContent || '');
        const shown = (!q || normalize(card.textContent).includes(q)) && (!chosen || itemCategory === chosen);
        card.hidden = !shown;
        if (shown) count++;
      });
      document.querySelector('#shop-count').textContent = count + (count === 1 ? ' piece' : ' pieces');
      document.querySelector('#no-matches').hidden = count !== 0;
    };
    search.addEventListener('input', filter); category.addEventListener('change', filter); filter();
  }
  const inquiry = document.getElementById('contact-inquiry');
  if (inquiry) {
    inquiry.addEventListener('submit', event => {
      event.preventDefault();
      if (!inquiry.reportValidity()) return;
      const data = new FormData(inquiry), message = [
        'Name: ' + data.get('name'), 'Email: ' + data.get('email'), 'Telephone: ' + (data.get('phone') || 'Not provided'), '', data.get('message')
      ].join('\n');
      const feedback = document.getElementById('contact-feedback');
      feedback.hidden = false; feedback.dataset.kind = 'info';
      feedback.textContent = 'Your email draft is opening. Review and send it from your email app. No inquiry has been sent by this website.';
      location.href = 'mailto:simbagallery001@gmail.com?subject=' + encodeURIComponent(data.get('subject')) + '&body=' + encodeURIComponent(message);
    });
    inquiry.addEventListener('reset', () => document.getElementById('contact-feedback').hidden = true);
  }
});
