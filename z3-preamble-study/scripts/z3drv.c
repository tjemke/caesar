/* Minimal z3 CLI replacement: evaluates SMT-LIB files with the bundled Z3 4.15.1.
   usage: z3drv [-p name=value ...] file.smt2 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <z3.h>

int main(int argc, char **argv) {
    const char *file = NULL;
    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-p") == 0 && i + 1 < argc) {
            char *kv = strdup(argv[++i]);
            char *eq = strchr(kv, '=');
            if (!eq) { fprintf(stderr, "bad -p %s\n", kv); return 2; }
            *eq = 0;
            Z3_global_param_set(kv, eq + 1);
        } else {
            file = argv[i];
        }
    }
    if (!file) { fprintf(stderr, "usage: z3drv [-p k=v] file.smt2\n"); return 2; }
    FILE *f = fopen(file, "rb");
    if (!f) { perror(file); return 2; }
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    char *buf = malloc(n + 1);
    if (fread(buf, 1, n, f) != (size_t)n) { perror("read"); return 2; }
    buf[n] = 0;
    fclose(f);
    Z3_config cfg = Z3_mk_config();
    Z3_context ctx = Z3_mk_context(cfg);
    Z3_del_config(cfg);
    const char *out = Z3_eval_smtlib2_string(ctx, buf);
    fputs(out, stdout);
    fflush(stdout);
    return 0;
}
