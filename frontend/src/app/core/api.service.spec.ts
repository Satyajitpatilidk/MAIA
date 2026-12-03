import { parseChatSseFrame } from './api.service';

describe('parseChatSseFrame', () => {
  it('parses event names and JSON payloads', () => {
    expect(parseChatSseFrame('event: delta\ndata: {"text":"hello"}')).toEqual({
      event: 'delta',
      data: { text: 'hello' },
    });
  });

  it('accepts CRLF and multiline JSON data fields', () => {
    expect(parseChatSseFrame('event: done\r\ndata: {\r\ndata: "status":"COMPLETED"\r\ndata: }')).toEqual({
      event: 'done',
      data: { status: 'COMPLETED' },
    });
  });

  it('ignores comment-only frames and rejects malformed payloads', () => {
    expect(parseChatSseFrame(': keep-alive')).toBeNull();
    expect(() => parseChatSseFrame('event: delta\ndata: not-json')).toThrow('invalid JSON');
  });
});
