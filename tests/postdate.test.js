'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { postedAt, ageToTime, countOld, BEFORE_CHATGPT } = require('../src/postdate.js');

const id = (iso) => String(BigInt(Date.parse(iso)) << 22n);
const OLD = id('2021-05-01T00:00:00Z');
const NEW = id('2025-05-01T00:00:00Z');

test('글 번호에서 올린 시각을 읽는다', () => {
  assert.equal(postedAt(`urn:li:activity:${OLD}`), Date.parse('2021-05-01T00:00:00Z'));
  assert.equal(postedAt(`https://www.linkedin.com/posts/a_b-activity-${OLD}-xY1z`), Date.parse('2021-05-01T00:00:00Z'));
  assert.equal(new Date(postedAt('urn:li:activity:7000000000000000000')).toISOString().slice(0, 10), '2022-11-20');
});

test('요즘 글이 옛날 글을 공유하면 요즘 글로 본다', () => {
  assert.equal(postedAt(`urn:li:activity:${OLD} urn:li:activity:${NEW}`), Date.parse('2025-05-01T00:00:00Z'));
});

test('번호가 없거나 말이 안 되면 null', () => {
  for (const v of ['text:-12345', '', null, 'urn:li:activity:1', 'urn:li:activity:99999999999999999999']) assert.equal(postedAt(v), null);
});

test('옛날 한국어 글만 센다', () => {
  assert.deepEqual(countOld({
    [`urn:li:activity:${OLD}`]: { engine: 'model', label: 'ai' },
    [`urn:li:activity:${NEW}`]: { engine: 'model', label: 'ai' },
    'text:1': { engine: 'model', label: 'none', postedAt: Date.parse('2020-01-01') },
    'text:2': { engine: 'model', label: 'none', postedAt: null },
    [`urn:li:share:${OLD}`]: { engine: 'rules', label: 'none' },
  }), { total: 2, ai: 1, undated: 1 });
});

test('화면의 날짜 표시를 읽는다', () => {
  const now = Date.parse('2026-12-28T00:00:00Z');
  for (const s of ['4년 •', '5년', '4년 전', ' 6yr • Edited • ', '4y ago']) assert.ok(ageToTime(s, now) < BEFORE_CHATGPT, s);
  for (const s of ['3년 •', '11개월 • 수정됨 •', '2w', '5 mo •', '3시간 •', '7m', '방금 5분 전'.slice(3)]) assert.ok(ageToTime(s, now) > BEFORE_CHATGPT, s);
  for (const s of ['4년차 개발자', '경력 4년', '2021년', '', null, '4년 동안 배운 것']) assert.equal(ageToTime(s, now), null, String(s));
});
