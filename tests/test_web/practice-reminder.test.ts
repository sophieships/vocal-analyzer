import assert from 'node:assert/strict';
import test from 'node:test';
import { foldLine, practiceReminderIcs } from '../../web/app/practice-reminder';

const crlf = (lines: string[]) => lines.join('\r\n') + '\r\n';

test('a weekly London reminder repeats on the chosen weekday in a full VTIMEZONE', () => {
  // Wednesday 2026-10-14 10:00 BST; Thursday 18:30 is the next occurrence.
  const ics = practiceReminderIcs({
    frequency: 'weekly',
    time: '18:30',
    weekday: 4,
    timeZone: 'Europe/London',
    now: new Date('2026-10-14T09:00:00Z'),
    uid: 'abc123@vocal-analyzer',
    url: 'https://example.test/vocal/#practice',
  });
  assert.equal(
    ics,
    crlf([
      'BEGIN:VCALENDAR',
      'VERSION:2.0',
      'PRODID:-//vocal-analyzer//Practice reminder//EN',
      'CALSCALE:GREGORIAN',
      'BEGIN:VTIMEZONE',
      'TZID:Europe/London',
      'BEGIN:DAYLIGHT',
      'DTSTART:20260329T010000',
      'TZOFFSETFROM:+0000',
      'TZOFFSETTO:+0100',
      'RRULE:FREQ=YEARLY;BYMONTH=3;BYDAY=-1SU',
      'END:DAYLIGHT',
      'BEGIN:STANDARD',
      'DTSTART:20261025T020000',
      'TZOFFSETFROM:+0100',
      'TZOFFSETTO:+0000',
      'RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=-1SU',
      'END:STANDARD',
      'END:VTIMEZONE',
      'BEGIN:VEVENT',
      'UID:abc123@vocal-analyzer',
      'DTSTAMP:20261014T090000Z',
      'DTSTART;TZID=Europe/London:20261015T183000',
      'DURATION:PT15M',
      'RRULE:FREQ=WEEKLY;BYDAY=TH',
      'SUMMARY:A few minutes of voice practice',
      'DESCRIPTION:Open Practice when you are ready. Skipping a day is fine\\; noth',
      ' ing is counted.',
      'URL:https://example.test/vocal/#practice',
      'TRANSP:TRANSPARENT',
      'BEGIN:VALARM',
      'ACTION:DISPLAY',
      'DESCRIPTION:A few minutes of voice practice',
      'TRIGGER:PT0M',
      'END:VALARM',
      'END:VEVENT',
      'END:VCALENDAR',
    ])
  );
});

test('a daily reminder whose time has passed today starts tomorrow, in a zone without daylight saving', () => {
  // 2026-10-14 23:30 UTC is 08:30 on Thursday 15 October in Tokyo; 07:05 has passed.
  const ics = practiceReminderIcs({
    frequency: 'daily',
    time: '07:05',
    weekday: 0,
    timeZone: 'Asia/Tokyo',
    now: new Date('2026-10-14T23:30:00Z'),
    uid: 'u@vocal-analyzer',
    url: 'http://127.0.0.1:8000/#practice',
  });
  assert.ok(
    ics.includes(
      crlf([
        'BEGIN:VTIMEZONE',
        'TZID:Asia/Tokyo',
        'BEGIN:STANDARD',
        'DTSTART:19700101T000000',
        'TZOFFSETFROM:+0900',
        'TZOFFSETTO:+0900',
        'END:STANDARD',
        'END:VTIMEZONE',
      ])
    )
  );
  assert.ok(
    ics.includes(
      '\r\nDTSTART;TZID=Asia/Tokyo:20261016T070500\r\nDURATION:PT15M\r\nRRULE:FREQ=DAILY\r\n'
    )
  );
});

test('a weekly reminder later today starts today', () => {
  const ics = practiceReminderIcs({
    frequency: 'weekly',
    time: '09:00',
    weekday: 3,
    timeZone: 'Asia/Tokyo',
    now: new Date('2026-10-13T23:30:00Z'),
    uid: 'u@vocal-analyzer',
    url: 'http://127.0.0.1:8000/#practice',
  });
  assert.ok(ics.includes('\r\nDTSTART;TZID=Asia/Tokyo:20261014T090000\r\n'));
  assert.ok(ics.includes('\r\nRRULE:FREQ=WEEKLY;BYDAY=WE\r\n'));
});

test('southern-hemisphere daylight saving ends in April and starts in October', () => {
  const ics = practiceReminderIcs({
    frequency: 'daily',
    time: '20:00',
    weekday: 0,
    timeZone: 'Australia/Sydney',
    now: new Date('2026-06-01T00:00:00Z'),
    uid: 'u@vocal-analyzer',
    url: 'http://127.0.0.1:8000/#practice',
  });
  assert.ok(
    ics.includes(
      crlf([
        'TZID:Australia/Sydney',
        'BEGIN:STANDARD',
        'DTSTART:20260405T030000',
        'TZOFFSETFROM:+1100',
        'TZOFFSETTO:+1000',
        'RRULE:FREQ=YEARLY;BYMONTH=4;BYDAY=1SU',
        'END:STANDARD',
        'BEGIN:DAYLIGHT',
        'DTSTART:20261004T020000',
        'TZOFFSETFROM:+1000',
        'TZOFFSETTO:+1100',
        'RRULE:FREQ=YEARLY;BYMONTH=10;BYDAY=1SU',
        'END:DAYLIGHT',
      ])
    )
  );
  assert.ok(ics.includes('\r\nDTSTART;TZID=Australia/Sydney:20260601T200000\r\n'));
});

test('a time that occurs twice when the clocks go back counts from its first occurrence', () => {
  // 06:10 UTC on 1 November 2026 is 01:10 EST, after New York's first 01:30 (05:30 UTC).
  const ics = practiceReminderIcs({
    frequency: 'daily',
    time: '01:30',
    weekday: 0,
    timeZone: 'America/New_York',
    now: new Date('2026-11-01T06:10:00Z'),
    uid: 'u@vocal-analyzer',
    url: 'http://127.0.0.1:8000/#practice',
  });
  assert.ok(ics.includes('\r\nDTSTART;TZID=America/New_York:20261102T013000\r\n'));
});

test('a time skipped when the clocks go forward still starts that day', () => {
  // 07:10 UTC on 8 March 2026 is 03:10 EDT; 02:30 does not exist and reads as 02:30 EST, 07:30 UTC.
  const ics = practiceReminderIcs({
    frequency: 'daily',
    time: '02:30',
    weekday: 0,
    timeZone: 'America/New_York',
    now: new Date('2026-03-08T07:10:00Z'),
    uid: 'u@vocal-analyzer',
    url: 'http://127.0.0.1:8000/#practice',
  });
  assert.ok(ics.includes('\r\nDTSTART;TZID=America/New_York:20260308T023000\r\n'));
});

test('a zone whose clocks change by an hour at 02:45 resolves repeated and skipped times', () => {
  // Chatham leaves +13:45 at 03:45 on 5 April 2026 (14:00 UTC on the 4th) for +12:45. At 14:10 UTC
  // the first 03:15 (13:30 UTC) has passed, so the reminder starts on the 6th.
  const repeated = practiceReminderIcs({
    frequency: 'daily',
    time: '03:15',
    weekday: 0,
    timeZone: 'Pacific/Chatham',
    now: new Date('2026-04-04T14:10:00Z'),
    uid: 'u@vocal-analyzer',
    url: 'http://127.0.0.1:8000/#practice',
  });
  assert.ok(repeated.includes('\r\nDTSTART;TZID=Pacific/Chatham:20260406T031500\r\n'));
  // On 27 September 2026 Chatham skips 02:45-03:45. At 13:50 UTC on the 26th (02:35 local), the
  // skipped 03:15 reads with +12:45 as 14:30 UTC, still ahead, so the reminder starts that day.
  const skipped = practiceReminderIcs({
    frequency: 'daily',
    time: '03:15',
    weekday: 0,
    timeZone: 'Pacific/Chatham',
    now: new Date('2026-09-26T13:50:00Z'),
    uid: 'u@vocal-analyzer',
    url: 'http://127.0.0.1:8000/#practice',
  });
  assert.ok(skipped.includes('\r\nDTSTART;TZID=Pacific/Chatham:20260927T031500\r\n'));
});

test('daylight saving that does not follow a fixed nth-weekday rule is listed year by year for 28 years', () => {
  // Israel moves its clocks forward on the Friday before the last Sunday of March: the last
  // Friday in 2026 and 2027, the fourth Friday (24 March) in 2028.
  const ics = practiceReminderIcs({
    frequency: 'daily',
    time: '20:00',
    weekday: 0,
    timeZone: 'Asia/Jerusalem',
    now: new Date('2026-06-01T00:00:00Z'),
    uid: 'u@vocal-analyzer',
    url: 'http://127.0.0.1:8000/#practice',
  });
  const vtimezone = ics.slice(ics.indexOf('BEGIN:VTIMEZONE'), ics.indexOf('END:VTIMEZONE'));
  assert.ok(!vtimezone.includes('RRULE'));
  // The listed changes run to the end of 2053, so the reminder stops repeating there.
  assert.ok(ics.includes('\r\nRRULE:FREQ=DAILY;UNTIL=20531231T235959Z\r\n'));
  assert.ok(
    vtimezone.startsWith(
      crlf([
        'BEGIN:VTIMEZONE',
        'TZID:Asia/Jerusalem',
        'BEGIN:STANDARD',
        'DTSTART:19700101T000000',
        'TZOFFSETFROM:+0200',
        'TZOFFSETTO:+0200',
        'END:STANDARD',
        'BEGIN:DAYLIGHT',
        'DTSTART:20260327T020000',
        'TZOFFSETFROM:+0200',
        'TZOFFSETTO:+0300',
        'END:DAYLIGHT',
      ])
    )
  );
  assert.ok(
    vtimezone.includes(
      crlf([
        'BEGIN:DAYLIGHT',
        'DTSTART:20280324T020000',
        'TZOFFSETFROM:+0200',
        'TZOFFSETTO:+0300',
        'END:DAYLIGHT',
      ])
    )
  );
  assert.ok(
    vtimezone.includes(
      crlf([
        'BEGIN:STANDARD',
        'DTSTART:20271031T020000',
        'TZOFFSETFROM:+0300',
        'TZOFFSETTO:+0200',
        'END:STANDARD',
      ])
    )
  );
});

test('lines fold at 75 octets without splitting a multi-byte character', () => {
  const ascii75 = 'X'.repeat(75);
  assert.equal(foldLine(ascii75), ascii75);
  assert.equal(foldLine(ascii75 + 'Y'), ascii75 + '\r\n Y');
  // "SUMMARY:" is 8 octets and each é is 2, so 33 of them fill 74 octets; a 34th would make 76.
  assert.equal(
    foldLine('SUMMARY:' + 'é'.repeat(40)),
    'SUMMARY:' + 'é'.repeat(33) + '\r\n ' + 'é'.repeat(7)
  );
});

test('a malformed time is refused', () => {
  assert.throws(
    () =>
      practiceReminderIcs({
        frequency: 'daily',
        time: '24:00',
        weekday: 0,
        timeZone: 'UTC',
        now: new Date('2026-10-14T00:00:00Z'),
        uid: 'u',
        url: 'u',
      }),
    RangeError
  );
});
