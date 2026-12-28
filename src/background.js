/*
 * 모델 파일을 읽어 content script 에 넘긴다.
 * web_accessible_resources 로 열면 LinkedIn 페이지도 이 파일을 볼 수 있어서 쓰지 않는다.
 * 모델 파일은 Git 에 없으므로, 없으면 null 을 돌려주고 확장은 규칙만으로 동작한다.
 */
chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (!msg || msg.type !== 'aipd:model') return undefined;
  fetch(chrome.runtime.getURL('models/wide.json'))
    .then((r) => (r.ok ? r.json() : null))
    .catch(() => null)
    .then(sendResponse);
  return true; // 비동기 응답
});
