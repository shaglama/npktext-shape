// Doors to some inner parts of HarfBuzz, for the drivers of the tests.
#include "hb.hh"
#include "hb-buffer.hh"
#include "hb-unicode.hh"
#include "hb-ot-layout.hh"
#include "hb-draw.hh"
#include "hb-paint.hh"
#include "hb-font.hh"
#include "hb-ot-face.hh"
#include "hb-ot-cmap-table.hh"
#include "hb-ot-hmtx-table.hh"
#include "hb-ot-kern-table.hh"
#include "OT/glyf/glyf.hh"
#include "hb-ot-map.hh"
#include "hb-ot-shape.hh"
#include "hb-ot-shaper.hh"
#include "hb-ot-shape-normalize.hh"
#include "hb-ot-layout-gdef-table.hh"
#include "hb-ot-layout-gsub-table.hh"
#include "hb-ot-layout-gpos-table.hh"
#include "hb-ot-shaper-arabic-table.hh"
#include "hb-ot-shaper-indic.hh"
#include "hb-ot-shaper-indic-machine.hh"
#include "hb-ot-shaper-khmer-machine.hh"
#include "hb-ot-shaper-myanmar-machine.hh"
#include "hb-ot-shaper-use-machine.hh"
#include "hb-ot-shaper-use-table.hh"

#define DOOR extern "C" __attribute__ ((visibility ("default")))
#pragma GCC diagnostic ignored "-Wmissing-declarations"

// Runs a program of edits on a buffer, the same as tests/wp02_buffer.npk does. `code` begins with the cluster level, the flags and the number of
// characters, and has a character and a cluster for each. Then come steps of four words: what to do, and three numbers that are brought into range by
// the state of the buffer. Writes glyph, cluster and flags of each glyph after `ok`, len and what is left of the work, and gives the number of words.
DOOR int
hbx_buffer (const uint32_t *code, unsigned words, uint32_t *out, unsigned most)
{
  hb_buffer_t *b = hb_buffer_create ();
  b->cluster_level = (hb_buffer_cluster_level_t) code[0];
  b->flags = (hb_buffer_flags_t) (code[1] & 4 ? HB_BUFFER_FLAG_PRODUCE_UNSAFE_TO_CONCAT : 0);
  unsigned n = code[2], at = 3;
  for (unsigned i = 0; i < n; i++, at += 2)
    b->add (code[at], code[at + 1]);
  b->enter ();
  b->clear_output ();
  for (; at + 4 <= words && b->successful; at += 4)
  {
    unsigned x = code[at + 1], y = code[at + 2], z = code[at + 3], left = b->len - b->idx;
    unsigned lo = x % (b->len + 1), hi = lo + y % (b->len - lo + 1);
    unsigned olo = x % (b->out_len + 1), ohi = olo + y % (b->out_len - olo + 1);
    bool on = b->have_output;
    switch (code[at])
    {
      case 0: if (!on) b->clear_output (); break;
      case 1: if (left) (void) b->next_glyph (); break;
      case 2: (void) b->next_glyphs (x % (left + 1)); break;
      case 3: if (on && left) (void) b->replace_glyph (y); break;
      case 4: if (on && left) { uint32_t g = y; (void) b->replace_glyphs (1 + x % left, 1, &g); } break;
      case 5: if (on && left) (void) b->output_glyph (y); break;
      case 6: if (on && left) (void) b->copy_glyph (); break;
      case 7: if (on && left) b->skip_glyph (); break;
      case 8: if (on && left) b->delete_glyph (); break;
      case 9: (void) b->move_to (x % ((on ? b->out_len + left : b->len) + 1)); break;
      case 10: if (lo >= b->idx || !on) b->merge_clusters (lo, hi); break;
      case 11: if (on) b->merge_out_clusters (olo, ohi); break;
      case 12: if (lo >= b->idx || !on) b->unsafe_to_break (lo, hi); break;
      case 13: if (lo >= b->idx || !on) b->unsafe_to_concat (lo, hi); break;
      case 14: if (on) b->unsafe_to_break_from_outbuffer (olo, b->idx + z % (left + 1)); break;
      case 15: if (on) b->unsafe_to_concat_from_outbuffer (olo, b->idx + z % (left + 1)); break;
      case 16: if (on) (void) b->sync (); break;
      case 17: if (!on) b->reverse (); break;
      case 18: if (!on) b->reverse_range (lo, hi); break;
      case 19: if (!on) b->reverse_clusters (); break;
      case 20: b->set_masks (z, 0xFF00, x % 40, y % 5 ? y % 60 : (unsigned) -1); break;
      case 21: if (lo >= b->idx || !on) b->merge_grapheme_clusters (lo, hi); break;
      case 22: if (on) b->merge_out_grapheme_clusters (olo, ohi); break;
      case 23: if (!on) { b->clear_positions (); b->delete_glyphs_inplace ([] (const hb_glyph_info_t *i) { return i->codepoint % 5 == 0; }); b->have_positions = false; b->idx = 0; } break;
      default: break;
    }
  }
  if (b->have_output) (void) b->sync ();
  unsigned used = 0;
  out[used++] = b->successful;
  out[used++] = b->len;
  out[used++] = b->max_ops < 0 ? 0 : (uint32_t) b->max_ops;
  for (unsigned i = 0; i < b->len && used + 3 <= most; i++)
  {
    out[used++] = b->info[i].codepoint;
    out[used++] = b->info[i].cluster;
    out[used++] = b->info[i].mask;
  }
  hb_buffer_destroy (b);
  return used;
}

// Everything about a character: general category, how it joins as the table has it (7: not there), combining class, the one for sorting, whether it is a
// picture, isn't drawn, or selects a variation, the script, what it decomposes to, its Indic category and position, and its USE category.
DOOR void
hbx_character (uint32_t c, uint32_t *out)
{
  hb_unicode_funcs_t *u = hb_unicode_funcs_get_default ();
  hb_codepoint_t a = 0, b = 0;
  if (!u->decompose (c, &a, &b)) a = 0;
  uint32_t all[] = {(uint32_t) u->general_category (c), joining_type (c), (uint32_t) u->combining_class (c), u->modified_combining_class (c),
                    (uint32_t) _hb_unicode_is_emoji_Extended_Pictographic (c), (uint32_t) u->is_default_ignorable (c),
                    (uint32_t) u->is_variation_selector (c), (uint32_t) u->script (c), a, b, hb_indic_get_categories (c), hb_use_get_category (c)};
  for (uint32_t v : all) *out++ = v;
}

DOOR uint32_t
hbx_compose (uint32_t a, uint32_t b)
{
  hb_codepoint_t ab = 0;
  return hb_unicode_funcs_get_default ()->compose (a, b, &ab) ? ab : 0;
}

// The syllables of texts that are given as categories: `lengths` has the length of each of `count` texts, which follow one another in `categories`. Writes
// for every character the kind of its syllable, and 16 more for the first of a syllable.
DOOR void
hbx_syllables (int machine, const uint8_t *categories, const uint32_t *lengths, unsigned count, uint8_t *out)
{
  hb_buffer_t *b = hb_buffer_create ();
  for (unsigned i = 0; i < count; i++)
  {
    hb_buffer_clear_contents (b);
    for (unsigned k = 0; k < lengths[i]; k++) b->add (0, k);
    b->enter ();
    for (unsigned k = 0; k < lengths[i]; k++) b->info[k].ot_shaper_var_u8_category () = categories[k];
    switch (machine)
    {
      case 0: find_syllables_indic (b); break;
      case 1: find_syllables_use (b); break;
      case 2: find_syllables_myanmar (b); break;
      default: find_syllables_khmer (b); break;
    }
    unsigned before = 0;
    for (unsigned k = 0; k < lengths[i]; k++)
    {
      unsigned s = b->info[k].syllable ();
      *out++ = (s & 15) | (s == before ? 0 : 16);
      before = s;
    }
    categories += lengths[i];
  }
  hb_buffer_destroy (b);
}

// The glyph of every character, 0 for none.
DOOR void
hbx_nominal_glyphs (hb_font_t *font, uint32_t *out)
{
  for (hb_codepoint_t c = 0; c < 0x110000; c++)
    if (!hb_font_get_nominal_glyph (font, c, &out[c])) out[c] = 0;
}

// Advance and left side bearing of the first `count` glyphs, as the tables have them.
DOOR void
hbx_metrics (hb_font_t *font, unsigned count, int32_t *out)
{
  const auto &hmtx = *font->face->table.hmtx;
  for (unsigned g = 0; g < count; g++)
  {
    int lsb;
    hmtx.get_leading_bearing_without_var_unscaled (g, &lsb);
    *out++ = hmtx.get_advance_without_var_unscaled (g);
    *out++ = lsb;
  }
}

// What horizontal kerning without GPOS says about pairs of glyphs.
DOOR void
hbx_kerning (hb_font_t *font, const uint32_t *pairs, unsigned count, int32_t *out)
{
  for (unsigned i = 0; i < count; i++)
    out[i] = font->face->table.kern->table->get_h_kerning (pairs[2 * i], pairs[2 * i + 1]);
}

// The outline of a glyph: for each command its number (move, line, quadratic, cubic, close), and six coordinates, both controls and the end, in font units.
struct recorder_t { float *out; unsigned used, most; bool tidy; };
static void
record (void *data, float op, float a, float b, float c, float d, float x, float y)
{
  recorder_t *r = (recorder_t *) data;
  if (r->used + 7 <= r->most)
  {
    float all[] = {op, a, b, c, d, x, y};
    memcpy (r->out + r->used, all, sizeof (all));
  }
  r->used += 7;
}
static void move_to (hb_draw_funcs_t *, void *d, hb_draw_state_t *, float x, float y, void *) { record (d, 0, 0, 0, 0, 0, x, y); }
static void line_to (hb_draw_funcs_t *, void *d, hb_draw_state_t *, float x, float y, void *) { record (d, 1, 0, 0, 0, 0, x, y); }
static void quad_to (hb_draw_funcs_t *, void *d, hb_draw_state_t *, float a, float b, float x, float y, void *) { record (d, 2, a, b, 0, 0, x, y); }
static void cubic_to (hb_draw_funcs_t *, void *d, hb_draw_state_t *, float a, float b, float c, float e, float x, float y, void *) { record (d, 3, a, b, c, e, x, y); }
static bool same_place (float a, float b) { return floorf (a * 64 + .5f) == floorf (b * 64 + .5f); }
static void close_path (hb_draw_funcs_t *, void *d, hb_draw_state_t *s, void *)
{
  recorder_t *r = (recorder_t *) d;
  // HarfBuzz ends a contour of a PostScript glyph with a line when it isn't back at its beginning, however little is missing.
  const float *last = r->out + r->used - 7;
  if (r->tidy && r->used >= 16 && r->used <= r->most && last[0] == 1 && same_place (last[-2], last[5]) && same_place (last[-1], last[6])) r->used -= 7;
  record (d, 4, 0, 0, 0, 0, s->path_start_x, s->path_start_y);
}

// Of `count` glyphs from `first` on: how many commands each has, 0 for one that isn't drawn, a 0, and seven numbers for each command. `kinds` says of every
// number what it is: 0 a count, 1 the 0, 2 the number of a command, 3 a coordinate. With `tidy` a contour isn't
// closed by a line that is shorter than 1/64. Gives how many numbers there are, which may be more than `most`.
DOOR unsigned
hbx_outlines (hb_font_t *font, unsigned first, unsigned count, bool tidy, float *out, uint8_t *kinds, unsigned most)
{
  static hb_draw_funcs_t *funcs;
  if (!funcs)
  {
    funcs = hb_draw_funcs_create ();
    hb_draw_funcs_set_move_to_func (funcs, move_to, nullptr, nullptr);
    hb_draw_funcs_set_line_to_func (funcs, line_to, nullptr, nullptr);
    hb_draw_funcs_set_quadratic_to_func (funcs, quad_to, nullptr, nullptr);
    hb_draw_funcs_set_cubic_to_func (funcs, cubic_to, nullptr, nullptr);
    hb_draw_funcs_set_close_path_func (funcs, close_path, nullptr, nullptr);
  }
  recorder_t r = {out, 0, most, tidy};
  for (unsigned g = first; g < first + count; g++)
  {
    unsigned head = r.used;
    r.used += 2;
    if (!hb_font_draw_glyph_or_fail (font, g, funcs, &r)) r.used = head + 2;
    unsigned n = r.used - head - 2;
    if (r.used > most) continue;
    out[head] = n / 7;
    out[head + 1] = 0;
    kinds[head] = 0;
    kinds[head + 1] = 1;
    for (unsigned k = 0; k < n; k++) kinds[head + 2 + k] = k % 7 ? 3 : 2;
  }
  return r.used;
}

// How a glyph with colours is painted. For each command fourteen numbers: what it is, in the order of PaintOp in outline_paint_sink.npk; the glyph; the
// colour with red in the highest byte, its alpha times that of the paint; whether it is the colour of the text; the offset of a stop; the number of stops; how
// a gradient goes on; the mode of a layer; and six numbers. Transforms that change nothing are left out.
struct paint_recorder_t { double *out; unsigned used, most; hb_vector_t<bool> skipped; };
static double *
paint_record (void *data, int op)
{
  static double nowhere[14];
  paint_recorder_t *r = (paint_recorder_t *) data;
  double *at = r->used + 14 <= r->most ? r->out + r->used : nowhere;
  memset (at, 0, 14 * sizeof (double));
  at[0] = op;
  r->used += 14;
  return at;
}
static void
paint_transform (hb_paint_funcs_t *, void *d, float xx, float yx, float xy, float yy, float dx, float dy, void *)
{
  bool plain = xx == 1 && yx == 0 && xy == 0 && yy == 1 && dx == 0 && dy == 0;
  ((paint_recorder_t *) d)->skipped.push (plain);
  if (plain) return;
  double *at = paint_record (d, 0);
  at[8] = xx; at[9] = yx; at[10] = xy; at[11] = yy; at[12] = dx; at[13] = dy;
}
static void paint_pop_transform (hb_paint_funcs_t *, void *d, void *) { if (!((paint_recorder_t *) d)->skipped.pop ()) paint_record (d, 1); }
static void paint_clip_glyph (hb_paint_funcs_t *, void *d, hb_codepoint_t glyph, hb_font_t *, void *) { paint_record (d, 2)[1] = glyph; }
static void
paint_clip_box (hb_paint_funcs_t *, void *d, float x0, float y0, float x1, float y1, void *)
{ double *at = paint_record (d, 3); at[8] = x0; at[9] = y0; at[10] = x1; at[11] = y1; }
static void paint_pop_clip (hb_paint_funcs_t *, void *d, void *) { paint_record (d, 4); }
static void paint_push_group (hb_paint_funcs_t *, void *d, hb_paint_composite_mode_t mode, void *) { paint_record (d, 5)[7] = mode; }
static void paint_pop_group (hb_paint_funcs_t *, void *d, hb_paint_composite_mode_t mode, void *) { paint_record (d, 6)[7] = mode; }
static void
paint_set_color (double *at, hb_bool_t text, hb_color_t c)
{
  at[2] = (double) ((unsigned) hb_color_get_red (c) << 24 | hb_color_get_green (c) << 16 | hb_color_get_blue (c) << 8 | hb_color_get_alpha (c));
  at[3] = text;
}
static void paint_color (hb_paint_funcs_t *, void *d, hb_bool_t text, hb_color_t c, void *) { paint_set_color (paint_record (d, 7), text, c); }
static double *
paint_gradient (void *d, int op, hb_color_line_t *line)
{
  double *at = paint_record (d, op);
  unsigned n = hb_color_line_get_color_stops (line, 0, nullptr, nullptr);
  at[5] = n;
  at[6] = hb_color_line_get_extend (line);
  for (unsigned i = 0; i < n; i++)
  {
    unsigned one = 1;
    hb_color_stop_t stop;
    hb_color_line_get_color_stops (line, i, &one, &stop);
    double *s = paint_record (d, 11);
    paint_set_color (s, stop.is_foreground, stop.color);
    s[4] = stop.offset;
  }
  return at;
}
static void
paint_linear (hb_paint_funcs_t *, void *d, hb_color_line_t *line, float x0, float y0, float x1, float y1, float x2, float y2, void *)
{ double *at = paint_gradient (d, 8, line); at[8] = x0; at[9] = y0; at[10] = x1; at[11] = y1; at[12] = x2; at[13] = y2; }
static void
paint_radial (hb_paint_funcs_t *, void *d, hb_color_line_t *line, float x0, float y0, float r0, float x1, float y1, float r1, void *)
{ double *at = paint_gradient (d, 9, line); at[8] = x0; at[9] = y0; at[10] = r0; at[11] = x1; at[12] = y1; at[13] = r1; }
static void
paint_sweep (hb_paint_funcs_t *, void *d, hb_color_line_t *line, float x0, float y0, float a0, float a1, void *)
{ double *at = paint_gradient (d, 10, line); at[8] = x0; at[9] = y0; at[10] = a0 / HB_PI; at[11] = a1 / HB_PI; }

DOOR unsigned
hbx_paint (hb_font_t *font, hb_codepoint_t glyph, unsigned palette, uint32_t text, double *out, unsigned most)
{
  static hb_paint_funcs_t *funcs;
  if (!funcs)
  {
    funcs = hb_paint_funcs_create ();
    hb_paint_funcs_set_push_transform_func (funcs, paint_transform, nullptr, nullptr);
    hb_paint_funcs_set_pop_transform_func (funcs, paint_pop_transform, nullptr, nullptr);
    hb_paint_funcs_set_push_clip_glyph_func (funcs, paint_clip_glyph, nullptr, nullptr);
    hb_paint_funcs_set_push_clip_rectangle_func (funcs, paint_clip_box, nullptr, nullptr);
    hb_paint_funcs_set_pop_clip_func (funcs, paint_pop_clip, nullptr, nullptr);
    hb_paint_funcs_set_push_group_for_func (funcs, paint_push_group, nullptr, nullptr);
    hb_paint_funcs_set_pop_group_func (funcs, paint_pop_group, nullptr, nullptr);
    hb_paint_funcs_set_color_func (funcs, paint_color, nullptr, nullptr);
    hb_paint_funcs_set_linear_gradient_func (funcs, paint_linear, nullptr, nullptr);
    hb_paint_funcs_set_radial_gradient_func (funcs, paint_radial, nullptr, nullptr);
    hb_paint_funcs_set_sweep_gradient_func (funcs, paint_sweep, nullptr, nullptr);
  }
  paint_recorder_t r = {out, 0, most, {}};
  hb_color_t color = HB_COLOR (text >> 8 & 255, text >> 16 & 255, text >> 24, text & 255);
  if (!hb_font_paint_glyph_or_fail (font, glyph, funcs, &r, palette, color)) return 0;
  return r.used / 14;
}

struct words_t
{
  uint32_t *at; unsigned used, most;
  void put (uint32_t v) { if (used < most) at[used] = v; used++; }
};

// HarfBuzz can find a point of an outline, but leaves that out of its own functions for a font.
static hb_bool_t
outline_point (hb_font_t *font, void *, hb_codepoint_t glyph, unsigned i, hb_position_t *x, hb_position_t *y, void *)
{ return font->face->table.glyf->get_contour_point (font, glyph, i, x, y); }

// What the tables for layout say, at the coordinates of the font: for each glyph its kind, a bit for each of the first 32 sets of marks, and its carets,
// their number first. Then for `GSUB` and `GPOS` the number of lookups, for each its flag, the number of its subtables, whether it is reverse, and the number
// of glyphs that it can begin with, with their numbers; the set of features for these coordinates; and for each feature its tag, the number of its lookups and
// these. `ask` has questions of five numbers, a table, three tags of a script and one of a language: the tag that was chosen, whether it is one of the
// three, the feature that is always there, and the number of other features and these; and for each of these which one is found by its tag.
DOOR unsigned
hbx_layout (hb_font_t *font, const uint32_t *ask, unsigned questions, uint32_t *out, unsigned most)
{
  words_t w = {out, 0, most};
  hb_face_t *face = font->face;
  hb_font_funcs_t *funcs = hb_font_funcs_create ();
  hb_font_funcs_set_glyph_contour_point_func (funcs, outline_point, nullptr, nullptr);
  hb_font_t *drawn = hb_font_create_sub_font (font);
  hb_font_set_funcs (drawn, funcs, nullptr, nullptr);
  const auto &gdef = *face->table.GDEF;
  unsigned glyphs = face->get_num_glyphs ();
  for (unsigned g = 0; g < glyphs; g++)
  {
    w.put (gdef.get_glyph_props (g));
    uint32_t sets = 0;
    for (unsigned i = 0; i < 32; i++) sets |= (uint32_t) gdef.table->mark_set_covers (i, g) << i;
    w.put (sets);
    hb_position_t carets[64];
    unsigned n = 64, all = hb_ot_layout_get_ligature_carets (drawn, HB_DIRECTION_LTR, g, 0, &n, carets);
    w.put (all);
    for (unsigned i = 0; i < n; i++) w.put (carets[i]);
  }
  hb_tag_t tables[] = {HB_OT_TAG_GSUB, HB_OT_TAG_GPOS};
  for (unsigned t = 0; t < 2; t++)
  {
    unsigned lookups = hb_ot_layout_table_get_lookup_count (face, tables[t]);
    w.put (lookups);
    for (unsigned i = 0; i < lookups; i++)
    {
      hb_set_t set;
      const OT::Lookup *l;
      bool reverse = false;
      if (t == 0) { const auto &s = face->table.GSUB->table->get_lookup (i); s.collect_coverage (&set); reverse = s.get_subtable_count () && s.is_reverse (); l = &s; }
      else { const auto &p = face->table.GPOS->table->get_lookup (i); p.collect_coverage (&set); l = &p; }
      w.put (l->get_props ());
      w.put (l->get_subtable_count ());
      w.put (reverse);
      w.put (set.get_population ());
      hb_codepoint_t g = HB_SET_VALUE_INVALID;
      while (set.next (&g)) w.put (g);
    }
    unsigned variation = 0, n;
    const int *coords = hb_font_get_var_coords_normalized (font, &n);
    hb_ot_layout_table_find_feature_variations (face, tables[t], coords, n, &variation);
    w.put (variation);
    unsigned features = hb_ot_layout_table_get_feature_tags (face, tables[t], 0, nullptr, nullptr);
    w.put (features);
    for (unsigned i = 0; i < features; i++)
    {
      unsigned one = 1, index[256], some = 256;
      hb_tag_t tag = 0;
      hb_ot_layout_table_get_feature_tags (face, tables[t], i, &one, &tag);
      w.put (tag);
      unsigned all = hb_ot_layout_feature_with_variations_get_lookups (face, tables[t], i, variation, 0, &some, index);
      w.put (all);
      for (unsigned k = 0; k < some; k++) w.put (index[k]);
    }
  }
  for (; questions; questions--, ask += 5)
  {
    hb_tag_t table = tables[ask[0]], chosen = 0;
    unsigned script = 0, language = 0, required = 0, some = 256, index[256], n = 0;
    hb_tag_t tags[3];
    for (unsigned i = 1; i < 4; i++) if (ask[i]) tags[n++] = ask[i];
    bool own = hb_ot_layout_table_select_script (face, table, n, tags, &script, &chosen);
    hb_ot_layout_script_select_language (face, table, script, ask[4] ? 1 : 0, ask + 4, &language);
    w.put (chosen);
    w.put (own);
    hb_ot_layout_language_get_required_feature_index (face, table, script, language, &required);
    w.put (required);
    unsigned all = hb_ot_layout_language_get_feature_indexes (face, table, script, language, 0, &some, index);
    w.put (all);
    for (unsigned k = 0; k < some; k++)
    {
      unsigned one = 1, found = 0;
      hb_tag_t tag = 0;
      hb_ot_layout_table_get_feature_tags (face, table, index[k], &one, &tag);
      hb_ot_layout_language_find_feature (face, table, script, language, tag, &found);
      w.put (index[k]);
      w.put (found);
    }
  }
  hb_font_destroy (drawn);
  hb_font_funcs_destroy (funcs);
  return w.used;
}

// Applies lookups to texts of glyphs. A text begins with nine numbers: its glyphs, its lookups, whether it runs from right to left, the flags and the
// cluster level of the buffer, the work and the length that are allowed, and what random numbers begin with. For each lookup there are its number, the bits
// that glyphs have for it, and four bits: ZWNJ and ZWJ are passed over, alternates are random, and syllables are kept apart. For each glyph there are its
// number, cluster and mask, the two upper bytes of `var1` and more bits for its lower half << 16, and `var2`. Writes for a text whether the buffer is good and its glyphs, for each glyph number, cluster, mask, `var1` and
// `var2`, and for `GPOS`, where a glyph is 500 + number % 100 wide, its advance and both offsets.
DOOR unsigned
hbx_lookups (hb_font_t *font, unsigned table, const uint32_t *in, unsigned words, uint32_t *out, unsigned most)
{
  words_t w = {out, 0, most};
  const uint32_t *stop = in + words;
  while (in < stop)
  {
    unsigned n = in[0], count = in[1];
    hb_buffer_t *b = hb_buffer_create ();
    b->flags = (hb_buffer_flags_t) (in[3] & 4 ? HB_BUFFER_FLAG_PRODUCE_UNSAFE_TO_CONCAT : 0);
    b->cluster_level = (hb_buffer_cluster_level_t) in[4];
    b->props.direction = in[2] ? HB_DIRECTION_RTL : HB_DIRECTION_LTR;
    const uint32_t *l = in + 8, *g = l + 3 * count;
    for (unsigned i = 0; i < n; i++) b->add (g[5 * i], g[5 * i + 1]);
    b->enter ();
    _hb_buffer_allocate_unicode_vars (b);
    _hb_buffer_allocate_gsubgpos_vars (b);
    HB_BUFFER_XALLOCATE_VAR (b, allocate_var, var1.u8[3]);          // the syllable. It would be used as a cache
    b->max_ops = in[5];
    b->max_len = in[6];
    b->random_state = in[7];
    hb_ot_layout_substitute_start_with_digest (font, b);
    for (unsigned i = 0; i < n; i++)
    {
      b->info[i].mask = g[5 * i + 2];
      b->info[i].var1.u8[2] = g[5 * i + 3];
      b->info[i].var1.u8[3] = g[5 * i + 3] >> 8;
      b->info[i].var1.u16[0] |= g[5 * i + 3] >> 16;
      b->info[i].var2.u32 = g[5 * i + 4];
    }
    hb_ot_map_t map;
    map.init ();
    for (unsigned i = 0; i < count; i++)
    {
      hb_ot_map_t::lookup_map_t *one = map.lookups[table].push ();
      one->index = l[3 * i];
      one->mask = l[3 * i + 1];
      one->auto_zwnj = l[3 * i + 2] & 1;
      one->auto_zwj = l[3 * i + 2] >> 1 & 1;
      one->random = l[3 * i + 2] >> 2 & 1;
      one->per_syllable = l[3 * i + 2] >> 3 & 1;
    }
    hb_ot_map_t::stage_map_t *stage = map.stages[table].push ();
    stage->last_lookup = count;
    stage->pause_func = nullptr;
    if (table == 0) map.substitute (nullptr, font, b);
    else
    {
      b->clear_positions ();
      for (unsigned i = 0; i < n; i++) b->pos[i].x_advance = 500 + b->info[i].codepoint % 100;
      OT::Layout::GPOS::position_start (font, b);
      map.position (nullptr, font, b);
      OT::Layout::GPOS::position_finish_offsets (font, b);
    }
    map.fini ();
    w.put (b->successful);
    w.put (b->len);
    for (unsigned i = 0; i < b->len; i++)
    {
      const hb_glyph_info_t &o = b->info[i];
      for (uint32_t v : {o.codepoint, o.cluster, o.mask, o.var1.u32, o.var2.u32}) w.put (v);
      if (table == 1) for (int v : {b->pos[i].x_advance, b->pos[i].x_offset, b->pos[i].y_offset}) w.put (v);
    }
    HB_BUFFER_XALLOCATE_VAR (b, deallocate_var, var1.u8[3]);
    _hb_buffer_deallocate_gsubgpos_vars (b);
    _hb_buffer_deallocate_unicode_vars (b);
    hb_buffer_destroy (b);
    in = g + 5 * n;
  }
  return w.used;
}

// Normalizes texts as a shaper wants it. A text begins with the number of its characters, the shaper as in Shaper of normalize.npk, whether the font places
// marks, the cluster level and the flags of the buffer; then there are a character and a cluster for each. Writes for a text whether the buffer is good, its length and for
// each character itself, cluster, mask, glyph and what Unicode says about it.
DOOR unsigned
hbx_normalize (hb_font_t *font, const uint32_t *in, unsigned words, uint32_t *out, unsigned most)
{
  static const hb_ot_shaper_t *shapers[] = {
    &_hb_ot_shaper_default, &_hb_ot_shaper_hangul, &_hb_ot_shaper_hebrew, &_hb_ot_shaper_arabic, &_hb_ot_shaper_indic, &_hb_ot_shaper_khmer,
    &_hb_ot_shaper_myanmar, &_hb_ot_shaper_myanmar_zawgyi, &_hb_ot_shaper_thai, &_hb_ot_shaper_use};
  words_t w = {out, 0, most};
  const uint32_t *stop = in + words;
  while (in < stop)
  {
    unsigned n = in[0];
    hb_ot_shape_plan_t plan;
    plan.map.init ();
    plan.shaper = shapers[in[1]];
    plan.has_gpos_mark = in[2];
    plan.data = nullptr;
    hb_buffer_t *b = hb_buffer_create ();
    b->cluster_level = (hb_buffer_cluster_level_t) in[3];
    b->flags = (hb_buffer_flags_t) (in[4] & 4 ? HB_BUFFER_FLAG_PRODUCE_UNSAFE_TO_CONCAT : 0);
    in += 5;
    for (unsigned i = 0; i < n; i++, in += 2) b->add (in[0], in[1]);
    b->enter ();
    _hb_buffer_allocate_unicode_vars (b);
    HB_BUFFER_XALLOCATE_VAR (b, allocate_var, var1.u32);
    for (unsigned i = 0; i < n; i++) _hb_glyph_info_set_unicode_props (&b->info[i], b);
    _hb_ot_shape_normalize (&plan, b, font);
    w.put (b->successful);
    w.put (b->len);
    for (unsigned i = 0; i < b->len; i++)
    {
      const hb_glyph_info_t &o = b->info[i];
      for (uint32_t v : {o.codepoint, o.cluster, o.mask, o.var1.u32, o.var2.u32 & 0xFFFFu}) w.put (v);
    }
    hb_buffer_destroy (b);
    plan.shaper = shapers[0];           // the others would throw data away that isn't there
  }
  return w.used;
}

// Shapes texts. A text begins with ten numbers: its bytes, the run in it from one byte to another, whether it runs from right to left, the script, the tag of a language
// system or 0, the cluster level, the flags as in buffer_types.npk, the features that are asked for, and 0 or, instead of the tag, the name of
// a language like "zh-mo" as its four letters. For each feature there are its tag, its value and from where to
// where it holds; then come the bytes, up to a multiple of four. Writes for a text whether the buffer is good, its length and for each glyph its number, cluster, flags,
// advance and both offsets.
DOOR unsigned
hbx_shape (hb_font_t *font, const uint32_t *in, unsigned words, uint32_t *out, unsigned most)
{
  words_t w = {out, 0, most};
  const uint32_t *stop = in + words;
  while (in < stop)
  {
    hb_buffer_t *b = hb_buffer_create ();
    hb_segment_properties_t props = HB_SEGMENT_PROPERTIES_DEFAULT;
    props.direction = in[3] ? HB_DIRECTION_RTL : HB_DIRECTION_LTR;
    props.script = (hb_script_t) in[4];
    char name[] = {(char) (in[9] >> 24), (char) (in[9] >> 16), (in[9] & 255) == ' ' ? '\0' : '-', (char) (in[9] >> 8), (char) in[9], '\0'};
    props.language = in[9] ? hb_language_from_string (name, -1) : in[5] ? hb_ot_tag_to_language (in[5]) : HB_LANGUAGE_INVALID;
    hb_buffer_set_segment_properties (b, &props);
    hb_buffer_set_cluster_level (b, (hb_buffer_cluster_level_t) in[6]);
    hb_buffer_set_flags (b, (hb_buffer_flags_t) ((in[7] & 1 ? HB_BUFFER_FLAG_PRESERVE_DEFAULT_IGNORABLES : 0) | (in[7] & 2 ? HB_BUFFER_FLAG_REMOVE_DEFAULT_IGNORABLES : 0)
                                               | (in[7] & 4 ? HB_BUFFER_FLAG_PRODUCE_UNSAFE_TO_CONCAT : 0)
                                               | (in[7] & 16 ? HB_BUFFER_FLAG_PRODUCE_SAFE_TO_INSERT_TATWEEL : 0)));
    unsigned count = in[8];
    const hb_feature_t *features = (const hb_feature_t *) (in + 10);
    const char *text = (const char *) (in + 10 + 4 * count);
    hb_buffer_add_utf8 (b, text, in[0], in[1], in[2] - in[1]);
    const char *shapers[] = {"ot", nullptr};
    w.put (hb_shape_full (font, b, features, count, shapers) && b->successful);
    w.put (b->len);
    for (unsigned i = 0; i < b->len; i++)
      for (uint32_t v : {b->info[i].codepoint, b->info[i].cluster, b->info[i].mask, (uint32_t) b->pos[i].x_advance, (uint32_t) b->pos[i].x_offset, (uint32_t) b->pos[i].y_offset})
        w.put (v);
    in += 10 + 4 * count + (in[0] + 3) / 4;
    hb_buffer_destroy (b);
  }
  return w.used;
}

// The same many times, to see how long it takes.
DOOR void
hbx_shape_often (hb_font_t *font, const uint32_t *in, unsigned words, uint32_t *out, unsigned most, unsigned times)
{
  while (times--) hbx_shape (font, in, words, out, most);
}

// The box of each glyph: left, bottom, right and top
DOOR void
hbx_boxes (hb_font_t *font, unsigned count, int32_t *out)
{
  for (unsigned g = 0; g < count; g++)
  {
    hb_glyph_extents_t e = {0, 0, 0, 0};
    hb_font_get_glyph_extents (font, g, &e);
    for (int32_t v : {e.x_bearing, e.y_bearing + e.height, e.x_bearing + e.width, e.y_bearing}) *out++ = v;
  }
}
