// Runs Bytebase's SQL review rules for Postgres on files, without a Bytebase server.
// The rules come from github.com/bytebase/omni (MIT), at the version that the Bytebase release uses. setup.sh builds this.
// usage: bytebase-lint [--version] file.sql ...     prints {file: [{rule, line, message}]}, or {file: {"error": ...}} if the file can't be parsed
package main

import (
	"encoding/json"
	"fmt"
	"maps"
	"os"
	"slices"
	"strings"

	"github.com/bytebase/omni/pg/ast"
	"github.com/bytebase/omni/pg/parser"
	pg "github.com/bytebase/omni/pg/v1review"
	"github.com/bytebase/omni/v1review"
)

var version = "?"

type finding struct {
	Rule    string `json:"rule"`
	Line    int32  `json:"line"`
	Message string `json:"message"`
}

// Rules that need a setting or a look at the database can't run on a file alone. They return an error or panic, and are left out.
func try(name string, rule v1review.Rule[ast.Node], in v1review.Input[ast.Node]) (out []v1review.Advice) {
	defer func() {
		if recover() != nil {
			out = nil
		}
	}()
	in.Request = v1review.Request{Type: name}
	out, err := rule(&in)
	if err != nil {
		return nil
	}
	return out
}

func review(sql string) ([]finding, error) {
	in, found := v1review.Input[ast.Node]{}, []finding{}
	for i, line := range strings.Split(strings.TrimRight(sql, "\n"), "\n") { // our files have one statement per line
		list, err := parser.Parse(line)
		if err != nil {
			return nil, err
		}
		for _, n := range list.Items {
			in.Nodes = append(in.Nodes, n)
			in.Statements = append(in.Statements, v1review.Statement[ast.Node]{Node: n, Text: line, Start: &v1review.Position{Line: int32(i + 1), Column: 1}})
		}
	}
	rules := pg.Engine.Rules()
	for _, name := range slices.Sorted(maps.Keys(rules)) {
		for _, a := range try(name, rules[name], in) {
			f := finding{Rule: name, Message: a.Content}
			if a.Start != nil {
				f.Line = a.Start.Line
			}
			found = append(found, f)
		}
	}
	return found, nil
}

func main() {
	if len(os.Args) == 2 && os.Args[1] == "--version" {
		fmt.Println("bytebase", version)
		return
	}
	out := map[string]any{}
	for _, f := range os.Args[1:] {
		text, err := os.ReadFile(f)
		if err != nil {
			fmt.Fprintln(os.Stderr, err)
			os.Exit(2)
		}
		if found, err := review(string(text)); err != nil {
			out[f] = map[string]string{"error": err.Error()}
		} else {
			out[f] = found
		}
	}
	json.NewEncoder(os.Stdout).Encode(out)
}
