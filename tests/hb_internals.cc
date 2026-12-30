// Doors to some inner parts of HarfBuzz, for the drivers of the tests.
#include "hb.hh"
#include "hb-buffer.hh"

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
