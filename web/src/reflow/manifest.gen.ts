// Generated from schema/manifest.schema.json by `cd web && bun run schema:gen`. Do not edit: edit the schema.

import type { Schema } from "./schema";

/** manifest.json of a published document: the index the web viewer reads (render/html.py, make_manifest). The source of truth for both sides: web/src/reflow/manifest.gen.ts is generated from it (cd web && bun run schema:gen), and tests/test_viewer_contract.py checks that Python's output validates against it. */
export type PublishedManifest = {
  /** The digest of the published output (reflow.output.stamp_version), which the viewer appends to asset URLs; the format number 2 when the converter wrote no digest. */
  v: string | number;
  title: string;
  /** Present when the converter found no title in the document and the title is the PDF's file name (analyze.title); the viewer then does not set it as a heading. */
  titleFromFileName?: true;
  /** BCP 47 language of the document. */
  lang: string;
  /** Text direction of the whole document. */
  dir: "ltr" | "rtl";
  /** The language of a right-to-left document's left-to-right blocks, when they read clearly as one language. */
  ltrLang?: string;
  pageCount: number;
  /** What a reviewer's decisions did to this build (analyze.decisions, docs/review-decisions.md). Present only when the conversion was given a decisions file; decisions.json lists each one. */
  reviewed?: {
    corrections: number;
    alts: number;
    dismissed: number;
    orphaned: number;
  };
  /** The most common page size in points, [width, height]; pages list the pages that differ. */
  pageSize: Size;
  /** A page's printed label is its number plus this offset, unless pages gives its label. */
  labelOffset: number;
  /** Each page's image is pages/NNNN.webp. */
  images: boolean;
  /** Widths in px of the page images written, ascending. The first is pages/NNNN.webp, each other pages/NNNN-<width>.webp. Present when images is true. */
  imageWidths?: number[];
  /** The pages that differ from pageSize or labelOffset, keyed by page number. */
  pages: {
    [key: string]: PageOverride;
  };
  /** How many chunks, from the first, the standalone index.html already contains. */
  inlineChunks: number;
  chunks: ManifestChunk[];
  /** The contents: top-level sections only when tocComplete is false (the full list is in toc.json). */
  toc: TocItem[];
  /** The base of the geometric scale the text counts are stored on: count = textBase^step - 1. */
  textBase: number;
  /** Each page's transcript size, in page order: [characters, blocks, lines], each a step on the textBase scale. */
  text: TextSize[];
  tocComplete: boolean;
  /** The original PDF has named AcroForm fields, and the transcript's controls say which. */
  fillable?: true;
};

export type Size = [number, number];

export type PageOverride = {
  /** Width in points. */
  w?: number;
  /** Height in points. */
  h?: number;
  /** The label the page prints. */
  label?: string;
};

/** One chunk page of the transcript: chunks/NNNN.html holds pages first to last. */
export type ManifestChunk = {
  href: string;
  first: number;
  last: number;
  heading: string | null;
};

export type TocItem = {
  level: number;
  text: string;
  /** Chunk href and the heading's anchor: chunks/0002.html#n12-ab12cd. */
  href: string;
  page: number;
};

export type TextSize = [number, number, number];

export const MANIFEST_SCHEMA: Schema = {
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "https://reflow.local/schema/manifest.schema.json",
  "title": "PublishedManifest",
  "description": "manifest.json of a published document: the index the web viewer reads (render/html.py, make_manifest). The source of truth for both sides: web/src/reflow/manifest.gen.ts is generated from it (cd web && bun run schema:gen), and tests/test_viewer_contract.py checks that Python's output validates against it.",
  "type": "object",
  "required": [
    "v",
    "title",
    "lang",
    "dir",
    "pageCount",
    "pageSize",
    "labelOffset",
    "images",
    "pages",
    "inlineChunks",
    "chunks",
    "toc",
    "textBase",
    "text",
    "tocComplete"
  ],
  "additionalProperties": false,
  "properties": {
    "v": {
      "description": "The digest of the published output (reflow.output.stamp_version), which the viewer appends to asset URLs; the format number 2 when the converter wrote no digest.",
      "type": [
        "string",
        "integer"
      ]
    },
    "title": {
      "type": "string"
    },
    "titleFromFileName": {
      "description": "Present when the converter found no title in the document and the title is the PDF's file name (analyze.title); the viewer then does not set it as a heading.",
      "const": true
    },
    "lang": {
      "description": "BCP 47 language of the document.",
      "type": "string"
    },
    "dir": {
      "description": "Text direction of the whole document.",
      "enum": [
        "ltr",
        "rtl"
      ]
    },
    "ltrLang": {
      "description": "The language of a right-to-left document's left-to-right blocks, when they read clearly as one language.",
      "type": "string"
    },
    "pageCount": {
      "type": "integer",
      "minimum": 0
    },
    "reviewed": {
      "description": "What a reviewer's decisions did to this build (analyze.decisions, docs/review-decisions.md). Present only when the conversion was given a decisions file; decisions.json lists each one.",
      "type": "object",
      "required": [
        "corrections",
        "alts",
        "dismissed",
        "orphaned"
      ],
      "additionalProperties": false,
      "properties": {
        "corrections": {
          "type": "integer",
          "minimum": 0
        },
        "alts": {
          "type": "integer",
          "minimum": 0
        },
        "dismissed": {
          "type": "integer",
          "minimum": 0
        },
        "orphaned": {
          "type": "integer",
          "minimum": 0
        }
      }
    },
    "pageSize": {
      "description": "The most common page size in points, [width, height]; pages list the pages that differ.",
      "$ref": "#/$defs/Size"
    },
    "labelOffset": {
      "description": "A page's printed label is its number plus this offset, unless pages gives its label.",
      "type": "integer"
    },
    "images": {
      "description": "Each page's image is pages/NNNN.webp.",
      "type": "boolean"
    },
    "imageWidths": {
      "description": "Widths in px of the page images written, ascending. The first is pages/NNNN.webp, each other pages/NNNN-<width>.webp. Present when images is true.",
      "type": "array",
      "items": {
        "type": "integer",
        "minimum": 1
      },
      "minItems": 1
    },
    "pages": {
      "description": "The pages that differ from pageSize or labelOffset, keyed by page number.",
      "type": "object",
      "propertyNames": {
        "pattern": "^[1-9][0-9]*$"
      },
      "additionalProperties": {
        "$ref": "#/$defs/PageOverride"
      }
    },
    "inlineChunks": {
      "description": "How many chunks, from the first, the standalone index.html already contains.",
      "type": "integer",
      "minimum": 0
    },
    "chunks": {
      "type": "array",
      "items": {
        "$ref": "#/$defs/ManifestChunk"
      }
    },
    "toc": {
      "description": "The contents: top-level sections only when tocComplete is false (the full list is in toc.json).",
      "type": "array",
      "items": {
        "$ref": "#/$defs/TocItem"
      }
    },
    "textBase": {
      "description": "The base of the geometric scale the text counts are stored on: count = textBase^step - 1.",
      "type": "number",
      "exclusiveMinimum": 1
    },
    "text": {
      "description": "Each page's transcript size, in page order: [characters, blocks, lines], each a step on the textBase scale.",
      "type": "array",
      "items": {
        "$ref": "#/$defs/TextSize"
      }
    },
    "tocComplete": {
      "type": "boolean"
    },
    "fillable": {
      "description": "The original PDF has named AcroForm fields, and the transcript's controls say which.",
      "const": true
    }
  },
  "$defs": {
    "Size": {
      "type": "array",
      "prefixItems": [
        {
          "type": "number"
        },
        {
          "type": "number"
        }
      ],
      "items": false,
      "minItems": 2
    },
    "PageOverride": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "w": {
          "description": "Width in points.",
          "type": "number"
        },
        "h": {
          "description": "Height in points.",
          "type": "number"
        },
        "label": {
          "description": "The label the page prints.",
          "type": "string"
        }
      }
    },
    "ManifestChunk": {
      "description": "One chunk page of the transcript: chunks/NNNN.html holds pages first to last.",
      "type": "object",
      "required": [
        "href",
        "first",
        "last",
        "heading"
      ],
      "additionalProperties": false,
      "properties": {
        "href": {
          "type": "string"
        },
        "first": {
          "type": "integer",
          "minimum": 1
        },
        "last": {
          "type": "integer",
          "minimum": 1
        },
        "heading": {
          "type": [
            "string",
            "null"
          ]
        }
      }
    },
    "TocItem": {
      "type": "object",
      "required": [
        "level",
        "text",
        "href",
        "page"
      ],
      "additionalProperties": false,
      "properties": {
        "level": {
          "type": "integer",
          "minimum": 1
        },
        "text": {
          "type": "string"
        },
        "href": {
          "description": "Chunk href and the heading's anchor: chunks/0002.html#n12-ab12cd.",
          "type": "string"
        },
        "page": {
          "type": "integer",
          "minimum": 1
        }
      }
    },
    "TextSize": {
      "type": "array",
      "prefixItems": [
        {
          "type": "integer",
          "minimum": 0
        },
        {
          "type": "integer",
          "minimum": 0
        },
        {
          "type": "integer",
          "minimum": 0
        }
      ],
      "items": false,
      "minItems": 3
    }
  }
};
