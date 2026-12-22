// The viewer of quarkos view. The window is opened as
//   index.html#i=N&f=URL&f=URL...
// (f: the file: URLs to show, i: the one to start with). Left and right go to the previous and the
// next file, Home and End to the first and the last, Escape or q close the window, f is full
// screen, a click on a picture toggles its real size, and Shift with left or right seeks 5 seconds
// in a video. Nothing here reads a file by script: the page only points an img, a video or a frame
// at it (the Content-Security-Policy allows nothing else, and no network).
'use strict';

const IMAGE = /\.(png|jpe?g|gif|webp|avif|bmp|svg|ico|apng)$/i;
const VIDEO = /\.(mp4|m4v|webm|mkv|mov|ogv|mp3|flac|ogg|oga|opus|m4a|wav|aac)$/i;
const PDF = /\.pdf$/i;

const params = new URLSearchParams(location.hash.slice(1));
const files = params.getAll('f');
let index = Math.min(Math.max(parseInt(params.get('i') || '0', 10) || 0, 0), Math.max(files.length - 1, 0));

const stage = document.getElementById('stage');
const bar = document.getElementById('bar');
const count = document.getElementById('count');
const nameEl = document.getElementById('name');
let hideTimer = 0;

function nameOf(url) {
  try { return decodeURIComponent(url.split('/').pop()); } catch (e) { return url.split('/').pop(); }
}

function flash() {
  bar.classList.add('show');
  clearTimeout(hideTimer);
  hideTimer = setTimeout(() => bar.classList.remove('show'), 2200);
}

function show(n) {
  if (!files.length) {
    stage.innerHTML = '<p class="none">Nothing to show.</p>';
    return;
  }
  index = (n + files.length) % files.length;
  const url = files[index];
  const name = nameOf(url);
  stage.replaceChildren();
  let el;
  if (PDF.test(name)) {
    el = document.createElement('iframe');
    el.src = url;
    el.addEventListener('load', () => { el.blur(); window.focus(); });
  } else if (VIDEO.test(name)) {
    el = document.createElement('video');
    el.src = url;
    el.controls = true;
    el.autoplay = true;
  } else if (IMAGE.test(name)) {
    el = document.createElement('img');
    el.src = url;
    el.alt = name;
    el.addEventListener('click', () => el.classList.toggle('actual'));
  } else {
    el = document.createElement('p');
    el.className = 'none';
    el.textContent = 'No viewer for ' + name;
  }
  stage.appendChild(el);
  document.title = name + ' - Viewer';
  count.textContent = (index + 1) + ' / ' + files.length;
  nameEl.textContent = name;
  flash();
}

function video() { return stage.querySelector('video'); }

window.addEventListener('keydown', (e) => {
  if (e.ctrlKey || e.altKey || e.metaKey) return;
  const v = video();
  switch (e.key) {
    case 'ArrowRight':
    case 'l':
      if (e.shiftKey && v) v.currentTime += 5; else show(index + 1);
      break;
    case 'ArrowLeft':
    case 'h':
      if (e.shiftKey && v) v.currentTime -= 5; else show(index - 1);
      break;
    case 'Home': show(0); break;
    case 'End': show(files.length - 1); break;
    case ' ':
      if (!v) return;
      if (v.paused) v.play(); else v.pause();
      break;
    case 'f':
      if (document.fullscreenElement) document.exitFullscreen(); else document.documentElement.requestFullscreen();
      break;
    case 'Escape':
    case 'q':
      if (document.fullscreenElement) document.exitFullscreen(); else window.close();
      break;
    default: return;
  }
  e.preventDefault();
});

document.getElementById('prev').addEventListener('click', () => show(index - 1));
document.getElementById('next').addEventListener('click', () => show(index + 1));
window.addEventListener('mousemove', flash);
if (files.length < 2) document.body.classList.add('single');
show(index);
