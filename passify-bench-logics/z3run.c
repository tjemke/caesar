#include <stdio.h>
#include <stdlib.h>
#include <z3.h>
int main(int argc, char **argv) {
    FILE *f = fopen(argv[1], "rb"); fseek(f, 0, SEEK_END); long n = ftell(f); rewind(f);
    char *buf = malloc(n + 1); fread(buf, 1, n, f); buf[n] = 0; fclose(f);
    Z3_global_param_set("verbose", "1000");
    Z3_config cfg = Z3_mk_config(); Z3_context ctx = Z3_mk_context(cfg);
    printf("%s\n", Z3_eval_smtlib2_string(ctx, buf));
    return 0;
}
