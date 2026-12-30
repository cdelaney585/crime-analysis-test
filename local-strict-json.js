export function parseStrictJson(text, parseNumber, maxDepth = Infinity) {
  let position = 0;
  const whitespace = () => {
    while (/[ \t\r\n]/.test(text[position] || "\0")) position++;
  };

  function string() {
    const start = position++;
    while (position < text.length) {
      const character = text[position++];
      if (character === '"') return JSON.parse(text.slice(start, position));
      if (character === "\\") position++;
    }
    throw new Error("unterminated string");
  }

  function value(depth) {
    if (depth > maxDepth) throw new Error("JSON nesting exceeds the supported depth");
    whitespace();
    const character = text[position];
    if (character === '"') return string();
    if (character === "[") {
      position++;
      const array = [];
      whitespace();
      if (text[position] === "]") { position++; return array; }
      while (true) {
        array.push(value(depth + 1));
        whitespace();
        if (text[position] === "]") { position++; return array; }
        if (text[position++] !== ",") throw new Error("invalid array");
      }
    }
    if (character === "{") {
      position++;
      const object = Object.create(null);
      const keys = new Set();
      whitespace();
      if (text[position] === "}") { position++; return object; }
      while (true) {
        whitespace();
        if (text[position] !== '"') throw new Error("invalid object key");
        const key = string();
        if (keys.has(key)) throw new Error("duplicate JSON object key");
        keys.add(key);
        whitespace();
        if (text[position++] !== ":") throw new Error("invalid object");
        object[key] = value(depth + 1);
        whitespace();
        if (text[position] === "}") { position++; return object; }
        if (text[position++] !== ",") throw new Error("invalid object");
      }
    }
    for (const [literal, result] of [["true", true], ["false", false], ["null", null]]) {
      if (text.startsWith(literal, position)) {
        position += literal.length;
        return result;
      }
    }
    const match =
      /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(text.slice(position));
    if (!match) throw new Error("invalid JSON value");
    position += match[0].length;
    return parseNumber(match[0]);
  }

  const result = value(0);
  whitespace();
  if (position !== text.length) throw new Error("trailing JSON");
  return result;
}
